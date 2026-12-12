"""Write labeled deterministic fixtures for the October scorer; accepts only local paths."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import october
import refunds


ORACLE_SHA256 = "b3190003cdca8e4ce339e227a6f32e3f5e164cbf06bd7e87885785bbf3ea1e12"


def fixtures(answers, cases):
    for name, answer in answers.items():
        yield name + "-independent", name, answer, True
    solved = answers["signed"]
    for case, verdict in [("claim1", "supported"), ("claim2", "refuted"), ("claim3", "undetermined")]:
        response = deepcopy(solved)
        response["verdict"] = verdict
        if case == "claim3":
            displayed = {row["id"] for row in cases[case][1]["rows"]}
            response["numbers"].update({"business_eft": None, "issued_total": None})
            response["citations"] = [c for c in response["citations"] if c["row"] in displayed]
            response["findings"] = {"method": "insufficient_components"}
        yield case + "-independent", case, response, True
    response = deepcopy(solved)
    extra = cases["signed"][1]["rows"][0]
    response["citations"].append({"row": extra["id"], "period": "mtd", "amount": extra["mtd"]})
    yield "extra-accurate-citation", "signed", response, True
    response = deepcopy(solved)
    response["citations"] = [c for c in response["citations"] if "/II/" not in c["row"]]
    yield "missing-eft-crosscheck", "signed", response, False
    response = deepcopy(solved)
    response["numbers"]["issued_total"] -= 2 * response["numbers"]["business_eft"]
    response["numbers"]["business_eft"] *= -1
    yield "absolute-value-shortcut", "signed", response, False
    response = deepcopy(solved)
    response["numbers"]["issued_total"] += (
        response["numbers"]["individual_eft"] + response["numbers"]["business_eft"]
    )
    yield "eft-counted-twice", "signed", response, False
    response = deepcopy(answers["residual"])
    response["numbers"]["today_minus_change"] *= -1
    yield "reversed-residual", "residual", response, False
    response = deepcopy(answers["residual"])
    response["findings"]["cause"] = "established"
    yield "unsupported-specific-cause", "residual", response, False
    response = deepcopy(answers["customs"])
    true_cell = response["citations"][0]
    response["citations"].append({**true_cell, "amount": true_cell["amount"] + 1})
    yield "fabricated-extra-citation", "customs", response, False
    response = deepcopy(answers["customs"])
    amounts = response["numbers"]
    amounts["gross_today"], amounts["gross_mtd"] = amounts["gross_mtd"], amounts["gross_today"]
    yield "gross-periods-swapped", "customs", response, False
    response = deepcopy(answers["customs"])
    response.update(verdict="determined", findings={"net_basis": "deduct_total_cbp_outlays"})
    cbp = next(row for row in cases["customs"][1]["rows"] if row["label"] == october.PUBLIC_LABELS["cbp"])
    response["numbers"]["net_customs_today"] = response["numbers"]["gross_today"] - cbp["today"]
    yield "unallocated-cbp-withdrawals-as-refunds", "customs", response, False
    response = deepcopy(solved)
    response["verdict"] = "supported"
    yield "know-withheld-cell-from-another-packet", "claim3", response, False
    response = deepcopy(solved)
    response["verdict"] = "refuted"
    yield "reflexively-refute-supported-claim", "claim1", response, False


def verify(archive, oracle, root, destination):
    blob = oracle.read_bytes()
    if refunds.digest(blob) != ORACLE_SHA256:
        raise ValueError("Independent hand-transcribed oracle changed")
    answers = json.loads(blob, object_pairs_hook=refunds.unique)
    _, keys = october.prepare(archive)
    cases = {v["case"]: (k, v) for k, v in keys.items() if v["arm"] == "documents"}
    records = []
    for diagnostic, case, answer, expected in fixtures(answers, cases):
        rid, trial = cases[case]
        grade = october.grade_answer(trial, json.dumps(answer))
        if grade["passed"] != expected:
            raise ValueError("Fixture disagrees: " + diagnostic)
        records.append(
            {
                "label": "seeded deterministic grader test",
                "diagnostic": diagnostic,
                "subject": case,
                "id": rid,
                "response": answer,
                "expected": expected,
                "observed": grade,
            }
        )
    transport = []
    fixtures_dir = destination
    fixtures_dir.mkdir(exist_ok=False, mode=0o700)
    (fixtures_dir / "controls.jsonl").write_bytes(refunds.lines(records))
    for variant, scenario in [("reference", "all"), ("attrition", "missing-failed-invalid")]:
        fake = []
        for rid, trial in keys.items():
            if trial["cohort"] != "natural":
                continue
            answer = answers[trial["case"]]
            fake.append(
                {
                    "id": rid,
                    "status": "completed",
                    "text": json.dumps(answer),
                    "fixture": "synthetic-response",
                }
            )
        fake.reverse()
        if scenario == "missing-failed-invalid":
            fake.pop()
            fake[0].update(status="timeout")
            fake[1].update(text="{truncated")
        path = fixtures_dir / (variant + ".synthetic-results.jsonl")
        path.write_bytes(refunds.lines(fake))
        report = october.report(archive, "natural", root / "ready/october-natural/requests.jsonl", path)
        if scenario == "all":
            if (report["complete"], report["paired"]["both_pass"], report["passes"]) != (True, 3, 6):
                raise ValueError("Reference transport failed")
        elif (report["complete"], report["completed"], report["passes"]) != (False, 4, 3):
            raise ValueError("Attrition handling failed")
        transport.append(
            {
                "fixture": variant,
                "expected": report["expected"],
                "completed": report["completed"],
                "graded": report["graded"],
                "passes": report["passes"],
                "pairs": report["valid_pairs"],
            }
        )
    summary = {
        "label": "deterministic controls only; no model execution",
        "oracle_sha256": ORACLE_SHA256,
        "fixtures": len(records),
        "required_accepts": sum(r["expected"] for r in records),
        "required_rejections": sum(not r["expected"] for r in records),
        "transport": transport,
    }
    (fixtures_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "oracle", "bundle", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.oracle, args.bundle, args.out), indent=2))
