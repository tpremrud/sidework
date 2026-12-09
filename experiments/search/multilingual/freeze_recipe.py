"""Freeze the last retained recipe and verify legacy code against the earlier receipt."""

import argparse
import csv
import json
from pathlib import Path

from ranking import HYPOTHESES, legacy
from tune import freeze


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("runs", type=Path)
    cli.add_argument("ledger", type=Path)
    args = cli.parse_args()
    with args.ledger.open(encoding="utf-8", newline="") as source:
        if source.readline().strip() != "# metric_direction: higher_is_better":
            raise ValueError("unexpected development ledger header")
        rows = list(csv.DictReader(source, delimiter="\t"))
    if [row["description"] for row in rows] != ["initial", *HYPOTHESES]:
        raise ValueError("expected all four configured trials")
    start = args.runs / rows[0]["run_id"] / "result.json"
    final = start
    initial = json.loads(start.read_bytes())
    for row in rows[1:]:
        path = args.runs / row["run_id"] / "result.json"
        result = json.loads(path.read_bytes())
        if (result["status"] != row["status"] or result["compared_with"] != final.parent.name
                or result["code_sha256"] != initial["code_sha256"]
                or result["data_sha256"] != initial["data_sha256"]):
            raise ValueError(f"inconsistent development lineage: {path}")
        if row["status"] == "keep":
            final = path
        elif row["status"] != "discard":
            raise ValueError(f"incomplete development trial: {path}")
    path = Path(__file__).resolve().parents[1] / "evidence/scale-1000/summary.json"
    expected_legacy_sha = json.loads(path.read_bytes())["runner_sha256"]
    if legacy.digest(Path(legacy.__file__).read_bytes()) != expected_legacy_sha:
        raise ValueError("legacy benchmark differs from the accepted US run")
    args.start = start
    args.incumbent = final
    freeze(args)


if __name__ == "__main__":
    main()
