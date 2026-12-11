"""Join every planned output to its packet before blind export, preserving missing cases."""

import argparse
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def records(root):
    rows = []
    for group, size in (("pilot", 40), ("diagnostic", 4)):
        base = root / group
        if not (base / "meter-after.json").exists():
            raise ValueError("Wait for dispatch to finish: " + group)
        schedule = read(base / "freeze.json")["schedule"]
        if len(schedule) != size:
            raise ValueError("Scheduled count changed")
        for case, arm in schedule:
            key = case + "-" + arm
            receipt = read(base / "receipts" / (key + ".json"))
            answer_file = base / "answers" / (key + ".json")
            result = read(answer_file) if answer_file.exists() else {}
            request = read(base / "cases" / case / "request.json")
            failure = (
                result.get("error") if receipt.get("exit") == 0 else receipt["state"]
            )
            if not result and not failure:
                raise ValueError("Successful receipt has no export: " + key)
            rows.append(
                {
                    "id": key,
                    "packet": request["packet"],
                    "gross_claim": not case.startswith("dev2"),
                    "answer": result.get("answer"),
                    "technical_failure": failure,
                }
            )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as output:
        json.dump(records(args.evidence), output, ensure_ascii=False, indent=2)
        output.write("\n")
