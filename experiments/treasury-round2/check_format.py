"""Create a portable fictional saved-run example and test that representation changes preserve content."""

import argparse
import copy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import format_replay
import refunds


def example():
    # Fictional amounts and labels. This exercise contains no provider output or Treasury record.
    cells = {
        "II_BUS_EFT": 18,
        "II_IND_EFT": 74,
        "V_BUS_EFT": 18,
        "V_IND_EFT": 74,
        "V_BUS_CHECK": 6,
        "V_IND_CHECK": 8,
    }
    rows = [
        {
            "id": key,
            "table": key.split("_")[0],
            "side": "withdrawals" if key.startswith("II_") else "",
            "cells": {"today": n},
        }
        for key, n in cells.items()
    ]
    case = {
        "case_id": "synthetic-refund-example",
        "units": "USD millions",
        "rows": rows,
    }
    totals = (92, 14, 106)
    citations = [
        {
            "row_id": r["id"],
            "column": "Today",
            "value": r["cells"]["today"],
            "table": r["table"],
        }
        for r in rows
    ]
    one = {
        "eft": 92,
        "checks": 14,
        "issued": 106,
        "units": "USD millions",
        "evidence": citations,
    }
    missing = copy.deepcopy(one)
    missing["evidence"] = [
        c
        for c in missing["evidence"]
        if not c["row_id"].startswith("V_") or "CHECK" in c["row_id"]
    ]
    return case, totals, one, missing


def grade(case, totals, raw):
    try:
        return format_replay.interpret(case, totals, raw, True)
    except ValueError:
        return {"passed": False, "invalid": True}


def verify():
    case, totals, answer, missing = example()
    raw = json.dumps(answer)
    fixed, changes = format_replay.project(case, raw, source_metadata=True)
    assert changes == {
        "flat_totals": True,
        "row_id_count": 6,
        "validated_metadata": 7,
        "today_case": 6,
    }
    assert (
        grade(case, totals, raw)["passed"]
        and grade(case, totals, json.dumps(fixed))["passed"]
    )
    assert grade(case, totals, json.dumps(missing))["correct_cells"] == 4
    rejected = {}

    def wrong(name, mutate):
        bad = copy.deepcopy(answer)
        mutate(bad)
        verdict = grade(case, totals, json.dumps(bad))
        assert not verdict["passed"], name
        rejected[name] = "invalid" if verdict.get("invalid") else "wrong"

    wrong("wrong final sum", lambda a: a.update(issued=108))
    wrong("same transfer counted twice", lambda a: a.update(issued=198))
    wrong("source row omitted", lambda a: a["evidence"].pop())
    wrong("duplicate citation", lambda a: a["evidence"].append(a["evidence"][0]))
    wrong("wrong period", lambda a: a["evidence"][0].update(column="mtd"))
    wrong("wrong cell value", lambda a: a["evidence"][0].update(value=-18))
    wrong("false table", lambda a: a["evidence"][0].update(table="V"))
    wrong("false side", lambda a: a["evidence"][0].update(side="deposits"))
    wrong("false units", lambda a: a.update(units="USD thousands"))
    wrong(
        "two number layouts",
        lambda a: a.update(numbers={"eft": 92, "checks": 14, "issued": 106}),
    )
    wrong("two row names", lambda a: a["evidence"][0].update(row="II_BUS_EFT"))
    wrong(
        "extra conclusion",
        lambda a: a.update(conclusion="The checks all cleared today"),
    )
    wrong("boolean amount", lambda a: a["evidence"][0].update(value=True))
    wrong("fractional amount", lambda a: a.update(issued=106.1))
    for label, value in (
        ("duplicate key", raw.replace('"issued": 106', '"issued": 106, "issued": 106')),
        ("NaN", raw.replace('"issued": 106', '"issued": NaN')),
    ):
        assert grade(case, totals, value).get("invalid")
        rejected[label] = "invalid"
    return {
        "kind": "synthetic only",
        "provider_calls": 0,
        "fully_supported_passed": True,
        "incomplete_evidence_cells": 4,
        "rejections": rejected,
    }


def save_example(directory):
    case, totals, good, missing = example()
    directory.mkdir(exist_ok=False)

    def save(name, obj):
        (directory / name).write_text(json.dumps(obj, indent=2) + "\n")

    save("source.json", case)
    ids = ["synthetic-partial", "synthetic-complete"]
    data = refunds.lines(
        [
            {"id": key, "status": "completed", "text": json.dumps(a)}
            for key, a in zip(ids, (missing, good))
        ]
    )
    (directory / "returns.jsonl").write_bytes(data)
    for label, rule in (
        ("original", lambda t: refunds.grade_refund_case(case, totals, t)),
        (
            "source-checked-format",
            lambda t: format_replay.interpret(case, totals, t, True),
        ),
    ):
        report = refunds.score(ids, data, lambda key, text: rule(text))
        report.update(
            kind="synthetic",
            rule=label,
            source_sha256=refunds.digest((directory / "source.json").read_bytes()),
            grader_sha256=refunds.HASHES["runtime/experiment_verifier.py"],
            projection_sha256=refunds.digest(Path(format_replay.__file__).read_bytes()),
        )
        save(label + "-grade.json", report)
    save("negative-controls.json", verify())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", type=Path)
    args = parser.parse_args()
    if args.example:
        save_example(args.example)
    print(json.dumps(verify(), indent=2))
