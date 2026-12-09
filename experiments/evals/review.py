"""Check the omission, replay parity, and invalid attempt handling."""

import argparse
import json
from pathlib import Path
import shutil
import tempfile

from evaluate import evaluate_variant, get_cases, summarize, verify


def review(bundle, evidence):
    clean = verify(bundle, evidence / "complete")
    omission = verify(bundle, evidence / "omission")
    before = clean["suites"]["always-abstain"]
    after = omission["suites"]["always-abstain"]
    missing_id, = after["missing_ids"]
    assert (before["expected"], before["scored"], before["correct_abstentions"]) == (24, 24, 12)
    assert (after["expected"], after["scored"], after["correct_abstentions"]) == (24, 23, 11)
    assert before["expected_unanswerable"] == after["expected_unanswerable"] == 12
    assert after["exact_match"] == after["token_f1"] == 11 / 24
    assert before["error"] == after["error"] == before["timeout"] == after["timeout"] == 0
    for variant, result in clean["suites"].items():
        if variant != "always-abstain":
            assert result == omission["suites"][variant]
    assert clean == json.loads((evidence / "complete-report.json").read_bytes())
    assert omission == json.loads((evidence / "omission-report.json").read_bytes())

    case = next(case for case in get_cases(bundle) if case["id"] == missing_id)
    for output, status in (({"status": "output", "prediction": None}, "error"),
                           ({"status": "timeout"}, "timeout")):
        rows = evaluate_variant(bundle, [case], [dict(output, id=missing_id)])
        measured = summarize("squad", rows)
        assert (measured["expected"], measured["scored"], measured[status]) == (1, 0, 1)
        assert measured["correct_abstentions"] == measured["exact_match"] == 0

    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp) / "complete"
        shutil.copytree(evidence / "complete", copy)
        path = copy / "always-abstain.jsonl"
        path.write_bytes(path.read_bytes() + b" ")
        try:
            verify(bundle, copy)
        except ValueError as exc:
            assert str(exc) == "Output digest mismatch: always-abstain.jsonl"
        else:
            raise AssertionError("Modified output passed digest validation")

    cloud = [json.loads(line) for line in (evidence / "archil.jsonl").read_text().splitlines()]
    exits = {row["role"]: row for row in cloud if row["event"] == "exit"}
    reader = next(row for row in cloud if row["event"] == "dispatch" and row["role"] == "fresh-reader")
    writer = exits["writer"]
    _, cloud_clean, cloud_omission = exits["fresh-reader"]["stdout"].splitlines()
    assert writer["utc"] <= reader["utc"] and reader["read_only"]
    assert json.loads(cloud_clean) == clean and json.loads(cloud_omission) == omission
    assert cloud[-1]["reports_match_local"]
    return {
        "missing_id": missing_id,
        "clean": {"expected": before["expected"], "scored": before["scored"],
                  "correct_abstentions": before["correct_abstentions"]},
        "omission": {"expected": after["expected"], "scored": after["scored"],
                     "correct_abstentions": after["correct_abstentions"], "missing": after["missing"]},
        "checks": ["unchanged scores for five other variants", "malformed prediction recorded as error",
                   "timeout kept distinct", "tampered output rejected",
                   "fresh read-only replay exactly matches local reports"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    print(json.dumps(review(args.bundle, args.evidence), indent=2))
