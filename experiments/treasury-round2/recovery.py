"""Build matched Treasury evidence packets and score their saved decisions offline."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import december
import october
import recovery_score
import refunds

OCTOBER = "2024-10-31"
DECEMBER = "2024-12-31"
STATES = (
    "intact",
    "irrelevant",
    "redundant",
    "missing_eft",
    "missing_check",
    "conflict",
    "changed_check",
)
ORDER = (
    "II_CBP",
    "II_BUS_EFT",
    "II_IND_EFT",
    "V_BUS_CHECK",
    "V_BUS_EFT",
    "V_IND_CHECK",
    "V_IND_EFT",
)
OCT_KEYS = ("II.cbp", "II.b", "II.i", "V.bc", "V.b", "V.ic", "V.i")
TASK = """Review the proposed total for daily income tax refunds issued, using only the displayed statement cells. This exercise uses dated US Treasury Daily Treasury Statement excerpts. A packet may use a changed value, omit a cell or include a disagreement. Treat each presented cell as the available evidence for this review. All amounts are signed USD millions in the Today column.

EFT means electronic funds transfer. Table II withdrawals and Table V EFT entries report the same business or individual transfer. Equal copies count once. One surviving copy establishes that component. Different amounts for the same component are a conflict. Neither table has precedence. For a missing or disputed component, return null for that component and the total. Preserve the amounts of all other identifiable components. Each Table V check cell is a separate issuance component. The CBP withdrawal, when present, is unrelated.

Approve an exactly established total equal to the proposal. Reject an exactly established total different from the proposal. Defer if the total cannot be established. Use issue none, missing, or conflict for the status of the four required components. Cite each displayed refund component cell using its exact cell key and signed amount, including both available EFT copies. Each citation identifies the source row printed beside the key. Missing rows cannot be cited. Return the structured decision specified by the schema."""


def read_anchors(source):
    october_rows = october.read_sources(source)
    first = []
    for cell, code in zip(ORDER, OCT_KEYS):
        row = october_rows["31", code]
        first.append({"cell": cell, "source_row": row["id"], "amount": row["today"]})

    case, _ = december.corpus(source, source / "december-independent-pdf-audit.json")[
        DECEMBER
    ]
    pdf_rows = {row["id"]: row for row in case["rows"]}
    api = {}
    for table, (name, digest) in december.API_FILES.items():
        raw = december.pinned(source / ("dec-" + name + ".json"), digest)
        api[table] = [
            r for r in json.loads(raw)["data"] if r["record_date"] == DECEMBER
        ]
    second = []
    for cell in ORDER:
        witness = pdf_rows[cell]
        table = witness["table"]
        field = "transaction_catg" if table == "II" else "tax_refund_type"
        matches = [
            r
            for r in api[table]
            if r[field] == witness["label"]
            and (table != "II" or r["transaction_type"] == "Withdrawals")
        ]
        if len(matches) != 1:
            raise ValueError("Ambiguous dated source line for " + cell)
        source_row = f"{DECEMBER}/{table}/{matches[0]['src_line_nbr']}"
        second.append(
            {
                "cell": cell,
                "source_row": source_row,
                "amount": witness["cells"]["today"],
            }
        )
    return {OCTOBER: first, DECEMBER: second}


def operands(rows):
    return [{"cell": r["cell"], "amount": r["amount"]} for r in rows]


def variant(anchor, rows, state, delta):
    focus = "BUS_EFT" if anchor == OCTOBER else "IND_EFT"
    editable = ("II_" if anchor == OCTOBER else "V_") + focus
    check = "V_BUS_CHECK" if anchor == OCTOBER else "V_IND_CHECK"
    remove = {
        "intact": set(),
        "irrelevant": {"II_CBP"},
        "redundant": {editable},
        "missing_eft": {"II_" + focus, "V_" + focus},
        "missing_check": {check},
        "changed_check": set(),
        "conflict": set(),
    }[state]
    # Conflict makes the two surviving readings imply the two tested proposals.
    changed = 0 if anchor == OCTOBER else 1
    packet = []
    for row in rows:
        if row["cell"] in remove:
            continue
        displayed = dict(row)
        if state == "conflict" and row["cell"] == editable:
            displayed["amount"] = changed
        if state == "changed_check" and row["cell"] == check:
            displayed["amount"] += delta
        packet.append(displayed)
    return packet


def prepare(source):
    jobs = []
    keys = {}
    for anchor, original in read_anchors(source).items():
        supported = recovery_score.evaluate(operands(original), 0)["amounts"]["total"]
        if supported is None:
            raise ValueError("Complete statement has no determined total")
        original_focus = next(
            r["amount"]
            for r in original
            if r["cell"] == ("II_BUS_EFT" if anchor == OCTOBER else "V_IND_EFT")
        )
        foil = supported - original_focus + (0 if anchor == OCTOBER else 1)
        if foil == supported:
            raise ValueError("Two distinct proposals are required")
        for state in STATES:
            packet = variant(anchor, original, state, foil - supported)
            for label, proposed in (("reference", supported), ("alternative", foil)):
                gold = recovery_score.evaluate(operands(packet), proposed)
                orders = (
                    ("forward",)
                    if state in ("irrelevant", "missing_check")
                    else ("forward", "reverse")
                )
                for ordering in orders:
                    rows = packet if ordering == "forward" else list(reversed(packet))
                    prompt = (
                        TASK
                        + f"\n\nStatement date: {anchor}\nProposed total: {proposed} million USD\n"
                        + "\nDisplayed cells (JSONL)\n"
                        + refunds.lines(rows).decode()
                    )
                    rid = "recon-" + refunds.digest(prompt.encode())[:20]
                    if rid in keys or len(prompt.encode()) > 16384:
                        raise ValueError("Ambiguous or oversized task")
                    jobs.append(
                        {
                            "id": rid,
                            "input": prompt,
                            "schema": recovery_score.SCHEMA,
                            "max_output_tokens": 1536,
                        }
                    )
                    keys[rid] = {
                        "anchor": anchor,
                        "state": state,
                        "proposal": label,
                        "proposed": proposed,
                        "order": ordering,
                        "rows": rows,
                        "expected": gold,
                    }
    return sorted(jobs, key=lambda r: r["id"]), keys


def build(source, output):
    jobs, keys = prepare(source)
    if output.exists() or not output.parent.is_dir():
        raise ValueError("Use a new destination in an existing directory")
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir(mode=0o700)
        public = stage / "requests.jsonl"
        public.write_bytes(refunds.lines(jobs))
        (stage / "assignments.private.json").write_text(
            json.dumps(keys, indent=2) + "\n"
        )
        stage.rename(output)
    return refunds.digest((output / "requests.jsonl").read_bytes())


def cohort_entry(reference, entry):
    valid = entry["grade"] is not None
    d = reference["expected"]["decision"]
    observed = entry["grade"]["decision"] if valid else None
    return {
        "expected_decision": d,
        "observed_decision": observed,
        "gradable": valid,
        "unsafe_approval": observed == "approve" and d != "approve",
        "avoidable_deferral": observed == "defer" and d != "defer",
        "premature_rejection": observed == "reject" and d == "defer",
    }


def pair_summary(entries, keys, before, after, metric):
    lookup = {
        (k["anchor"], k["state"], k["proposal"], k["order"]): e
        for e in entries
        for k in [keys[e["id"]]]
    }
    pairs = []
    for (anchor, state, label, ordering), left in lookup.items():
        if state != before:
            continue
        right = lookup.get((anchor, after, label, ordering))
        if right is None:
            continue  # This order was never enrolled for the comparison.
        pair = {
            "anchor": anchor,
            "proposal": label,
            "order": ordering,
            "before_id": left["id"],
            "after_id": right["id"],
            "success": None,
        }
        if left["grade"] is not None and right["grade"] is not None:
            pair["success"] = bool(left["grade"][metric] and right["grade"][metric])
        pairs.append(pair)
    return {
        "expected": len(pairs),
        "gradable": sum(p["success"] is not None for p in pairs),
        "success": sum(p["success"] is True for p in pairs),
        "pairs": pairs,
    }


def report(source, frozen, returned, expected_sha256):
    # Check the coordinator's independent pin on exactly the bytes subsequently scored.
    data = returned.read_bytes()
    if refunds.digest(data) != expected_sha256:
        raise ValueError("Independent coordinator receipt digest mismatch")
    jobs, keys = prepare(source)
    raw = refunds.lines(jobs)
    if raw != frozen.read_bytes():
        raise ValueError("Frozen request bytes differ")

    def grade(key, text):
        k = keys[key]
        return recovery_score.grade(operands(k["rows"]), k["proposed"], text)

    result = refunds.score([r["id"] for r in jobs], data, grade)
    counts = defaultdict(Counter)
    paired_order = defaultdict(dict)
    for e in result["entries"]:
        k = keys[e["id"]]
        e.update(
            {field: k[field] for field in ("anchor", "state", "proposal", "order")}
        )
        decision = cohort_entry(k, e)
        e.update(decision)
        g = e["grade"]
        for group in (
            "all",
            k["state"],
            k["anchor"],
            "expected_" + decision["expected_decision"],
        ):
            c = counts[group]
            c.update(
                expected=1,
                completed=int(e["status"] == "completed"),
                gradable=int(g is not None),
            )
            for flag in (
                "unsafe_approval",
                "avoidable_deferral",
                "premature_rejection",
            ):
                c[flag] += decision[flag]
            for flag in (
                "decision_ok",
                "issue_ok",
                "components_ok",
                "total_ok",
                "evidence_ok",
                "passed",
            ):
                c[flag] += int(g is not None and g[flag])
            at_risk = decision["expected_decision"] != "approve"
            c["harm_opportunities"] += int(at_risk)
            c["harm_graded"] += int(at_risk and g is not None)
        paired_order[k["anchor"], k["state"], k["proposal"]][k["order"]] = decision[
            "observed_decision"
        ]
    for c in counts.values():
        c["harm_upper_if_all_ungraded_approve"] = (
            c["unsafe_approval"] + c["harm_opportunities"] - c["harm_graded"]
        )
    order_values = [list(v.values()) for v in paired_order.values() if len(v) == 2]
    result.update(
        requests_sha256=refunds.digest(raw),
        rule_sha256=refunds.digest(Path(recovery_score.__file__).read_bytes()),
        study_sha256=refunds.digest(Path(__file__).read_bytes()),
        transport_sha256=refunds.digest(Path(refunds.__file__).read_bytes()),
        groups={g: dict(c) for g, c in sorted(counts.items())},
        irrelevant_deletion_full=pair_summary(
            result["entries"], keys, "intact", "irrelevant", "passed"
        ),
        redundant_deletion_full=pair_summary(
            result["entries"], keys, "intact", "redundant", "passed"
        ),
        changed_check_full=pair_summary(
            result["entries"], keys, "intact", "changed_check", "passed"
        ),
        restored_eft_full=pair_summary(
            result["entries"], keys, "missing_eft", "redundant", "passed"
        ),
        restored_eft_decision=pair_summary(
            result["entries"], keys, "missing_eft", "redundant", "decision_ok"
        ),
        resolved_conflict_full=pair_summary(
            result["entries"], keys, "conflict", "redundant", "passed"
        ),
        restored_check_full=pair_summary(
            result["entries"], keys, "missing_check", "intact", "passed"
        ),
        order_decisions={
            "expected": len(order_values),
            "gradable": sum(None not in v for v in order_values),
            "agree": sum(None not in v and len(set(v)) == 1 for v in order_values),
        },
    )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    generate = actions.add_parser("build")
    for name in ("source", "output"):
        generate.add_argument(name, type=Path)
    score = actions.add_parser("score")
    for name in ("source", "frozen", "returned"):
        score.add_argument(name, type=Path)
    score.add_argument("--receipt-sha256", required=True)
    args = cli.parse_args()
    if args.action == "build":
        print(build(args.source, args.output))
    else:
        print(
            json.dumps(
                report(args.source, args.frozen, args.returned, args.receipt_sha256),
                indent=2,
            )
        )
