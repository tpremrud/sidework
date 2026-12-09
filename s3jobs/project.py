"""Run a project source collection, or replay an owner's trusted comparison."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
from uuid import uuid4

from research_worker import check_snapshot, collect, encoded, replay, sha
from research_history import history, receipt_for


HERE = Path(__file__).resolve().parent
DEFAULT_SCRIPT = HERE.parent / "spikes/project-example/compare.py"


def archil(action, locator, args):
    from archil import Archil, ExecMountSpec
    if not re.fullmatch(r"sidework-research-[a-f0-9]{32}", locator):
        raise ValueError("invalid project snapshot locator")
    command = shlex.join(["python3", "-I", "-B", "-c", (HERE / "research_worker.py").read_text(),
                          action, "/mnt/archil/workspace/" + locator, json.dumps(args)])
    api_key = os.getenv("ARCHIL_API_KEY") or (Path.home() / ".config/sidework/archil-api-key").read_text().strip()
    with Archil(api_key=api_key, region=os.environ["ARCHIL_REGION"], timeout=65, max_throttle_wait=0) as client:
        disk_id = os.environ["SIDEWORK_ARCHIL_DISK_ID"]
        mount = ExecMountSpec(disk_id, read_only=True) if action == "read" else ExecMountSpec(disk_id, conditional=True)
        result = client.exec(command=command, disks={"workspace": mount}, timeout_seconds=45)
    if result.exit_code:
        raise RuntimeError(f"Archil {action} worker exited {result.exit_code}: {result.stderr[-240:]}")
    return json.loads(result.stdout)


def new_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(encoded(data))
            f.flush()
            os.fsync(f.fileno())
            os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    reader = subs.add_parser("history", help="validate Projects evidence on this computer")
    reader.add_argument("--root", type=Path, required=True)
    c, r = subs.add_parser("collect"), subs.add_parser("replay")
    for p in (c, r):
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--script", type=Path, default=DEFAULT_SCRIPT,
                       help="trusted comparison program, supplied again when replaying")
        p.add_argument("--backend", choices=("local", "archil"), default=None)
    r.add_argument("--snapshot", type=Path, required=True)
    r.add_argument("--expect-snapshot", help="source identity selected before confirming the replay")
    r.add_argument("--rule", action="append", required=True, metavar="PYTHON_MINOR")
    args = parser.parse_args(argv)
    if args.action == "history":
        print(json.dumps(history(args.root, DEFAULT_SCRIPT)))
        return
    if args.out.exists() or (args.action == "replay" and receipt_for(args.out).exists()):
        raise FileExistsError(f"choose a new output path: {args.out}")
    script = args.script.read_text()
    if args.action == "collect":
        backend = args.backend or os.getenv("SIDEWORK_RESEARCH_BACKEND", "local")
        if backend not in ("local", "archil"):
            raise ValueError("unknown research backend")
        locator = "sidework-research-" + uuid4().hex if backend == "archil" else None
        record = archil("collect", locator, {"script": script}) if locator else collect(script)
        check_snapshot(record, record["snapshotId"])
        args.out.mkdir(parents=True, exist_ok=False)
        new_file(args.out / "snapshot.json", {"backend": backend, "locator": locator, "record": record})
    else:
        if any(not re.fullmatch(r"[0-9]+\.[0-9]+", rule) for rule in args.rule):
            raise ValueError("use Python minor versions such as 3.12")
        saved = json.loads((args.snapshot / "snapshot.json").read_bytes())
        snapshot = saved["record"]
        check_snapshot(snapshot, args.expect_snapshot or snapshot["snapshotId"])
        backend = args.backend or saved["backend"]
        run = uuid4().hex
        if backend == "archil":
            reported = archil("replay", saved["locator"], {
                "snapshotId": snapshot["snapshotId"], "script": script, "rules": args.rule, "runId": run})
            record = archil("read", saved["locator"], {
                "snapshotId": snapshot["snapshotId"], "runId": run, "sha256": sha(encoded(reported))})
        else:
            record = replay(snapshot, args.rule, script, run)
        record = {**record, "localReceiptVersion": 1}
        new_file(receipt_for(args.out), sha(encoded(record)))
        new_file(args.out, record)
    print(json.dumps(record))


if __name__ == "__main__":
    try:
        cli()
    except (OSError, ValueError, KeyError, ImportError, RuntimeError) as error:
        sys.exit(str(error))
