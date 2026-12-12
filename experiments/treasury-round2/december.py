"""Reconcile two previously excluded public statements against an independent PDF witness."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refunds

DATES = ("2024-12-17", "2024-12-31")
PDF_HASHES = {
    "20241217": "6bc4a7f9f23842f7d67e4a6f186f6732a30d203ce87e7293d8eeb04b6ef37071",
    "20241231": "393adc31929ca685305d3f682c78f8920f28172ee87d9663b3c534b7c62fa910",
}
API_FILES = {
    "II": (
        "deposits_withdrawals_operating_cash",
        "53e0be324a7c718cefc49ed7dd2fb6a0abda611c5e8e1be80e2cecdf066a613c",
    ),
    "V": (
        "income_tax_refunds_issued",
        "f8d6e0075c413cfa808911b466cd3a74d71f47b4e4414d799069225869032677",
    ),
}
WITNESS = "714cb4b417c57121132db894661fd70bc1866d669c98a59941f06c4567ace16f"
ROW_IDS = (
    "II_CBP",
    "II_BUS_EFT",
    "II_IND_EFT",
    "II_SSA",
    "V_BUS_CHECK",
    "V_BUS_EFT",
    "V_IND_CHECK",
    "V_IND_EFT",
)


def pinned(path, expected):
    data = path.read_bytes()
    if refunds.digest(data) != expected:
        raise ValueError("Source digest mismatch: " + path.name)
    return data


def corpus(source, witness):
    reference = json.loads(pinned(witness, WITNESS))["sources"]
    api = {}
    for table, (name, digest) in API_FILES.items():
        doc = json.loads(pinned(source / ("dec-" + name + ".json"), digest))
        items = doc["data"]
        if (
            set(r["record_date"] for r in items) != set(DATES)
            or len(items) != doc["meta"]["total-count"]
        ):
            raise ValueError("Unexpected API date or pagination")
        api[table] = items
    cases = {}
    for date in DATES:
        stamp = date.replace("-", "")
        pinned(source / (stamp + ".pdf"), PDF_HASHES[stamp])
        witness_case = reference[stamp]
        if witness_case["pdf_sha256"] != PDF_HASHES[stamp]:
            raise ValueError("PDF witness mismatch")
        rows = []
        for key in ROW_IDS:
            w = witness_case["rows"][key]
            table = w["table"]
            prefix = "transaction" if table == "II" else "tax_refund"
            label_key = "transaction_catg" if table == "II" else "tax_refund_type"
            matches = [
                r
                for r in api[table]
                if r["record_date"] == date
                and r[label_key] == w["printed_label"]
                and (table != "II" or r["transaction_type"] == "Withdrawals")
            ]
            if len(matches) != 1 or matches[0]["table_nbr"] != table:
                raise ValueError("Missing or ambiguous API row: " + key)
            row = matches[0]
            cells = {
                period: int(row[f"{prefix}_{period}_amt"])
                for period in ("today", "mtd", "fytd")
            }
            if cells != {k: v["amount"] for k, v in w["cells"].items()}:
                raise ValueError("API and independent PDF disagree: " + key)
            rows.append(
                {
                    "id": key,
                    "table": table,
                    "side": "withdrawals" if table == "II" else "",
                    "label": w["printed_label"],
                    "cells": cells,
                }
            )
        independent = witness_case["independent_reference"]["today"]
        totals = (
            independent["eft"],
            independent["checks"],
            independent["unique_issued_total"],
        )
        case = {"case_id": date, "units": "USD millions", "rows": rows}
        # Cross-check all operand amounts and the independent answer before any request exists.
        gold = baseline(case)
        if not refunds.grade_refund_case(case, totals, json.dumps(gold))["passed"]:
            raise ValueError("Independent arithmetic control disagrees")
        cases[date] = (case, totals)
    return cases


def baseline(case):
    required = [r for r in case["rows"] if r["id"] not in ("II_CBP", "II_SSA")]
    cells = [
        {"row": r["id"], "column": "today", "value": r["cells"]["today"]}
        for r in required
    ]
    accounts = {r["row"]: r["value"] for r in cells}
    eft = sum(accounts[k] for k in ("V_BUS_EFT", "V_IND_EFT"))
    checks = sum(accounts[k] for k in ("V_BUS_CHECK", "V_IND_CHECK"))
    return {
        "evidence": cells,
        "numbers": {"eft": eft, "checks": checks, "issued": eft + checks},
    }


def closed(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def build(cases):
    cell = closed(
        {
            "row": {"type": "string"},
            "column": {"type": "string"},
            "value": {"type": "integer"},
        }
    )
    amounts = closed({k: {"type": "integer"} for k in ("eft", "checks", "issued")})
    schema = closed({"evidence": {"type": "array", "items": cell}, "numbers": amounts})
    requests = []
    assignments = {}
    for index, (case, totals) in enumerate(cases.values()):
        pair = refunds.render_pair(case)
        # Counterbalance dispatch order across the two dates.
        for request in pair if index == 0 else reversed(pair):
            requests.append({**request, "schema": schema})
            assignments[request["id"]] = (case, totals)
    return requests, assignments


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["build", "score"])
    for name in ("source", "witness", "frozen"):
        p.add_argument(name, type=Path)
    p.add_argument("returned", nargs="?", type=Path)
    args = p.parse_args()
    cases = corpus(args.source, args.witness)
    requests, assignments = build(cases)
    raw = refunds.lines(requests)
    if args.action == "build":
        with args.frozen.open("xb") as f:
            f.write(raw)
        print(refunds.digest(raw))
        return
    if args.frozen.read_bytes() != raw or not args.returned:
        raise ValueError("Supply the frozen request bytes and returned JSONL")

    def grade(key, text):
        case, totals = assignments[key]
        return refunds.grade_refund_case(case, totals, text)

    out = refunds.score(assignments, args.returned.read_bytes(), grade)
    entries = {r["id"]: r for r in out["entries"]}
    outcomes = {}
    for date in DATES:
        rows = [entries[f"refund-{date}-{a}"] for a in refunds.ARMS]
        outcomes[date] = refunds.paired_outcome(
            {"entries": rows, "complete": all(r["grade"] is not None for r in rows)}
        )
    out.update(
        pair_outcomes=outcomes,
        requests_sha256=refunds.digest(raw),
        scorer_sha256=refunds.digest(Path(__file__).read_bytes()),
        shared_scorer_sha256=refunds.digest(Path(refunds.__file__).read_bytes()),
    )
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
