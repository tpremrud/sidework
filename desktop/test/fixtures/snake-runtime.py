"""Serve the two read-only CLI responses for the archived completed Snake run."""

import json
from pathlib import Path
import sys

trace = Path(__file__).resolve().parents[3] / "s3jobs/evidence/combined-rex-2026-12-07.json"
run = json.loads(trace.read_text())["previously_recorded_live_snake"]
row = {key: run[key] for key in ("id", "task", "project", "snapshot", "status", "finished_at")}
base = f"archil://{run['region']}/<disk>/sidework/{run['id']}/1"
row.update(kind="check", sequence=1, source=base, artifact=base + "/result.txt")

if sys.argv[1:] == ["runs", "--metadata-only"]:
    print(json.dumps([{**row, "result": None}]))
elif sys.argv[1:] == ["show", row["id"]]:
    print(json.dumps({**row, "result": run["result"]}))
else:
    sys.exit("Unexpected runtime request")
