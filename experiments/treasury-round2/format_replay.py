"""Regrade saved refund content using two unambiguous number layouts, entirely offline."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refunds

NUMBERS = {"eft", "checks", "issued"}


def project(case, raw, *, source_metadata):
    """Translate spelling and nesting only. Never change an operand, amount or citation count."""
    answer = json.loads(
        raw, object_pairs_hook=refunds.unique, parse_constant=refunds.reject_constant
    )
    if not isinstance(answer, dict):
        raise ValueError("Expected an object")
    changes = {
        "flat_totals": False,
        "row_id_count": 0,
        "validated_metadata": 0,
        "today_case": 0,
    }
    if source_metadata and "units" in answer:
        if answer.pop("units") != case["units"]:
            raise ValueError("Units contradict the displayed statement")
        changes["validated_metadata"] += 1
    if set(answer) == NUMBERS | {"evidence"}:
        numbers = {k: answer[k] for k in sorted(NUMBERS)}
        changes["flat_totals"] = True
    elif set(answer) == {"evidence", "numbers"}:
        numbers = answer["numbers"]
    else:
        raise ValueError("Unexpected or overlapping root fields")
    if (
        not isinstance(numbers, dict)
        or set(numbers) != NUMBERS
        or not all(type(n) is int for n in numbers.values())
    ):
        raise ValueError("Expected three integer fields")
    if not isinstance(answer["evidence"], list):
        raise ValueError("Expected a citation list")
    source = {r["id"]: r for r in case["rows"]}
    evidence = []
    for cell in answer["evidence"]:
        if not isinstance(cell, dict):
            raise ValueError("Expected a source cell")
        if "row_id" in cell:
            if "row" in cell:
                raise ValueError("Conflicting row identifiers")
            cell["row"] = cell.pop("row_id")
            changes["row_id_count"] += 1
        if not isinstance(cell.get("row"), str):
            raise ValueError("Missing row identifier")
        if source_metadata:
            for field in ("table", "side"):
                if field in cell:
                    row = source.get(cell["row"])
                    if row is None or cell.pop(field) != row[field]:
                        raise ValueError("Claimed source table or side is unsupported")
                    changes["validated_metadata"] += 1
            if cell.get("column") == "Today":
                cell["column"] = "today"
                changes["today_case"] += 1
        if (
            set(cell) != {"row", "column", "value"}
            or not isinstance(cell["column"], str)
            or type(cell["value"]) is not int
        ):
            raise ValueError("Unsupported citation shape")
        evidence.append(cell)
    return {"numbers": numbers, "evidence": evidence}, changes


def interpret(case, totals, text, source_metadata):
    candidate, changes = project(case, text, source_metadata=source_metadata)
    serialized = json.dumps(candidate, sort_keys=True, separators=(",", ":"))
    grade = refunds.grade_refund_case(case, totals, serialized)
    grade.update(
        format_changes=changes,
        projected_answer_sha256=refunds.digest(serialized.encode()),
    )
    return grade


def replay(date, frozen, returned):
    requests = refunds.requests(date)
    data = refunds.lines(requests)
    if data != frozen:
        raise ValueError("Request freeze changed")
    ids = [row["id"] for row in requests]
    case = refunds.packet(date)
    totals = refunds.SOURCE_TOTALS[date]
    rules = {
        "original": lambda _, text: refunds.grade_refund_case(case, totals, text),
        "june_two_layouts": lambda _, text: interpret(case, totals, text, False),
        "post_april_source_metadata": lambda _, text: interpret(
            case, totals, text, True
        ),
    }
    reports = {}
    for name, grade in rules.items():
        report = refunds.score(ids, returned, grade)
        report["pair_outcome"] = refunds.paired_outcome(report)
        reports[name] = report
    return {
        "method": "Original grade plus exploratory format-only regrades after seeing development returns.",
        "requests_sha256": refunds.digest(frozen),
        "results_sha256": refunds.digest(returned),
        "projection_sha256": refunds.digest(Path(__file__).read_bytes()),
        "transport_sha256": refunds.digest(Path(refunds.__file__).read_bytes()),
        "primary_sha256": refunds.HASHES["runtime/experiment_verifier.py"],
        "rules": reports,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("date", choices=refunds.DATES)
    cli.add_argument("frozen", type=Path)
    cli.add_argument("returned", type=Path)
    args = cli.parse_args()
    print(
        json.dumps(
            replay(args.date, args.frozen.read_bytes(), args.returned.read_bytes()),
            indent=2,
        )
    )
