"""Execute and record the bounded classic loop, one fresh child process per trial."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

from ranking import HYPOTHESES


def read_result(directory):
    return json.loads((directory / "result.json").read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("runs", type=Path)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    tune = Path(__file__).with_name("tune.py")
    start = args.runs / "mlesci-261208-dev-00-initial"
    current = start
    with args.ledger.open("x", encoding="utf-8", newline="") as log:
        log.write("# metric_direction: higher_is_better\n")
        writer = csv.writer(log, delimiter="\t")
        writer.writerow((
            "iteration", "timestamp", "base_commit", "metric", "delta", "guard",
            "guard-metric", "status", "description", "run_id", "recipe",
        ))
        print("[autoresearch] mode: classic", flush=True)
        for iteration, hypothesis in enumerate(("initial", *HYPOTHESES)):
            run = args.runs / f"mlesci-261208-dev-{iteration:02}-{hypothesis}"
            cmd = [sys.executable, "-B", str(tune), str(args.data), hypothesis, "--output", str(run)]
            if iteration:
                cmd += ["--start", str(start / "result.json"), "--incumbent", str(current / "result.json")]
            completion = subprocess.run(cmd)
            stamp = datetime.now(timezone.utc).isoformat()
            if completion.returncode:
                writer.writerow((iteration, stamp, "-", "-", "-", "failed", "-", "crash", hypothesis, run.name, "-"))
                raise SystemExit(completion.returncode)
            result = read_result(run)
            guards = result["guards"]
            writer.writerow((
                iteration, stamp, result["base_commit"], f'{result["equal_locale_mean"]:.12f}',
                f'{result["delta"]:.12f}', "pass", guards.get("min_locale_delta_from_start", "-"),
                result["status"], hypothesis, run.name, json.dumps(result["recipe"], sort_keys=True),
            ))
            log.flush()
            if result["status"] == "keep":
                current = run
    print(f"Frozen candidate should use {current / 'result.json'}")


if __name__ == "__main__":
    main()
