"""Serve the two read-only CLI responses for the archived completed Snake run."""

import json
import os
from pathlib import Path
import sys

trace = Path(__file__).resolve().parents[3] / "s3jobs/evidence/combined-rex-2026-12-07.json"
run = json.loads(trace.read_text())["previously_recorded_live_snake"]
row = {key: run[key] for key in ("id", "task", "project", "snapshot", "status", "finished_at")}
base = f"archil://{run['region']}/<disk>/sidework/{run['id']}/1"
row.update(kind="check", sequence=1, source=base, artifact=base + "/result.txt", files=run["files"])
events = [
    {"attempt": 1, "phase": "failed", "at": run["started_at"], "detail": "Fixture check failed"},
    {"attempt": 2, "phase": "ready", "at": run["finished_at"], "detail": None},
]

library = Path(os.environ["SIDEWORK_DATA_DIR"])
library.mkdir(parents=True, exist_ok=True)
retry_stage = library / "retry-stage"
if retry_stage.exists():
    status = retry_stage.read_text()
    row.update(status=status, attempt=2 if status == "ready" else 1)
sync_only = (library / "sync-only").exists()
if sync_only:
    row.update(kind="sync", source=None, artifact=None)
newer = {**row, "id": "next-snake-run", "sequence": 2, "result": "New check outcome"}
with (library / "runtime-calls").open("a") as log:
    print(" ".join(sys.argv[1:]).replace("runs --metadata-only", "runs"), file=log)

if sys.argv[1:] == ["runs", "--metadata-only"]:
    rows = [row, newer] if (library / "publish-next").exists() else [row]
    print(json.dumps([{**item, "result": None} for item in rows]))
elif sys.argv[1:] == ["show", row["id"]]:
    print(json.dumps({**row, "result": None if sync_only else run["result"], "events": [] if sync_only else events}))
elif sys.argv[1:] == ["show", newer["id"]]:
    print(json.dumps(newer))
else:
    sys.exit("Unexpected runtime request")
