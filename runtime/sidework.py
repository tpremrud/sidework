#!/usr/bin/env python3
"""Submit project checks or run the independent SideWork controller. All client replies are JSON."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from backend import Backend
from store import connect, now, projects, read_selection, reconcile, register, submission_definition, submit, view, work_one
from worker import safe_name

HERE = Path(__file__).resolve()


def home_path():
    default = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "sidework"
    return Path(os.environ.get("SIDEWORK_DATA_DIR", default)).expanduser().resolve() / "runtime"


def configuration(args):
    selected = sorted(set(safe_name(f) for f in args.file))
    root = Path(args.root).expanduser().resolve(strict=True)
    if not root.is_dir() or not args.project.strip() or not args.task.strip():
        raise ValueError("Choose a folder, project name and current task")
    if len(selected) > 50 or any(len(f) > 250 for f in selected):
        raise ValueError("Choose up to 50 files with paths of at most 250 characters")
    if args.check not in selected or not args.check.endswith((".py", ".sh")):
        raise ValueError("Select the trusted .py or .sh check in --file too")
    if args.output in selected:
        raise ValueError("The declared output must be separate from every selected input")
    result = {"root": str(root), "files": selected, "task": args.task, "check": args.check,
              "args": args.arg, "output": safe_name(args.output) if args.output else None,
              "auto": args.auto, "backend": args.backend}
    if args.backend == "archil":
        if not args.disk or not args.region:
            raise ValueError("Archil needs SIDEWORK_ARCHIL_DISK_ID and ARCHIL_REGION")
        result.update(disk=args.disk, region=args.region)
    return result


def lock_controller(home):
    handle = (home / "controller.lock").open("a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise ValueError("The controller is already running")
    return handle


def serve(db, home, once, interval):
    with lock_controller(home):
        with db:
            db.execute("""INSERT INTO events SELECT id,attempt,?,'unknown','Interrupted dispatch' FROM runs WHERE status='running'""", (now(),))
            db.execute("""UPDATE runs SET status='unknown',finished_at=?,error='Controller stopped during dispatch; reconcile before retry'
                          WHERE status='running'""", (now(),))
        if once:
            return {"processed": work_one(db, home)}
        # Explore keeps a separate work queue. Its clock can tick during a long project check.
        import threading
        stop = threading.Event()
        def tick_explore():
            script = HERE.parent.parent / "s3jobs/feed.py"
            while not stop.is_set():
                if script.is_file():
                    try:
                        subprocess.run([sys.executable, str(script), "tick"], timeout=120,
                                       stdout=subprocess.DEVNULL, check=False)
                    except (OSError, subprocess.TimeoutExpired) as exc:
                        print(f"Explore tick: {exc}", file=sys.stderr, flush=True)
                stop.wait(max(interval, 5))
        thread = threading.Thread(target=tick_explore, daemon=True)
        thread.start()
        def shutdown(*_):
            stop.set()
        signal.signal(signal.SIGTERM, shutdown)
        signal.signal(signal.SIGINT, shutdown)
        try:
            while not stop.is_set():
                if work_one(db, home) is None:
                    stop.wait(interval)
        finally:
            stop.set()
        return {"stopped": True}


def main():
    if sys.argv[1:2] == ["experiment"]:
        from experiment_cli import command
        return command(sys.argv[2:], home_path())
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    for name in ["preview", "configure", "confirm"]:
        p = commands.add_parser(name)
        p.add_argument("project")
        p.add_argument("root")
        p.add_argument("--file", action="append", required=True)
        p.add_argument("--task", required=True)
        p.add_argument("--check", required=True)
        p.add_argument("--arg", action="append", default=[])
        p.add_argument("--output", help="Declared UTF-8 result file, otherwise use stdout")
        p.add_argument("--auto", action="store_true", help="Run the registered check on each new synced snapshot")
        p.add_argument("--backend", choices=["local", "archil"], default="local")
        p.add_argument("--disk", default=os.getenv("SIDEWORK_ARCHIL_DISK_ID"))
        p.add_argument("--region", default=os.getenv("ARCHIL_REGION"))
        if name == "confirm":
            p.add_argument("--preview", required=True, help="Confirmation digest returned by preview")
            p.add_argument("--key", help="Use the same key to retrieve the receipt for the same submission")
    for name in ["sync", "run"]:
        p = commands.add_parser(name)
        p.add_argument("project")
        p.add_argument("--key", help="Use the same key to retrieve the receipt for the same submission")
        p.add_argument("--expect-config", help="Require the config_digest shown by projects")
    commands.add_parser("projects")
    p = commands.add_parser("runs")
    p.add_argument("--metadata-only", action="store_true", help="List recorded statuses without opening result files")
    p = commands.add_parser("show")
    p.add_argument("id")
    p.add_argument("--verify-source", action="store_true", help="Read accepted artifact again from its backing store")
    p = commands.add_parser("retry")
    p.add_argument("id")
    p.add_argument("--reconciled", action="store_true")
    p = commands.add_parser("serve")
    p.add_argument("--once", action="store_true")
    p.add_argument("--interval", type=float, default=2)
    commands.add_parser("start")
    args = parser.parse_args()
    home = home_path()
    db = connect(home)
    try:
        if args.cmd in {"configure", "preview", "confirm"}:
            try:
                config = configuration(args)
            except (ValueError, OSError) as error:
                if args.cmd != "confirm":
                    raise
                raise ValueError(f"Run preview again before confirming. {error}") from error
            if args.cmd == "preview":
                snapshot, files = read_selection(config)
                _, confirmation = submission_definition(args.project, config, snapshot)
                return {"project": args.project, "snapshot": snapshot, "files": list(files), "config": config,
                        "confirmation": confirmation}
            if args.cmd == "confirm":
                return submit(db, args.project, args.key, False, config=config, confirmation=args.preview)
            return register(db, args.project, config)
        if args.cmd in {"sync", "run"}:
            return submit(db, args.project, args.key, args.cmd == "run", expected_config=args.expect_config)
        if args.cmd == "projects":
            return projects(db)
        if args.cmd == "runs":
            return [view(home, r, include_text=not args.metadata_only)
                    for r in db.execute("SELECT * FROM runs ORDER BY seq DESC")]
        if args.cmd == "show":
            row = db.execute("SELECT * FROM runs WHERE id=?", (args.id,)).fetchone()
            if not row:
                raise ValueError("Unknown run ID")
            card = view(home, row)
            card["events"] = [dict(event) for event in db.execute(
                "SELECT at,attempt,phase,detail FROM events WHERE run=? ORDER BY rowid", (args.id,))]
            if args.verify_source and row["kind"] == "check" and card["status"] == "ready":
                backend = Backend(json.loads(row["config"]), home)
                observed = backend.call("read", f"{row['id']}/{row['attempt']}",
                                        {"snapshot": row["snapshot"], "receipt": json.loads(row["receipt"])})
                if observed["text"] != card["result"]:
                    raise ValueError("Source and accepted result differ")
                card["verified_source"] = True
            return card
        if args.cmd == "retry":
            return reconcile(db, args.id, confirmed=args.reconciled)
        if args.cmd == "start":
            with (home / "controller.log").open("a") as log:
                proc = subprocess.Popen([sys.executable, str(HERE), "serve"], stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=log, start_new_session=True, close_fds=True)
            try:
                code = proc.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                return {"pid": proc.pid, "log": str(home / "controller.log")}
            raise ValueError(f"Controller did not start (exit {code}). See {home / 'controller.log'}")
        if not 0.1 <= args.interval <= 300:
            raise ValueError("Polling interval must be between 0.1 and 300 seconds")
        return serve(db, home, args.once, args.interval)
    finally:
        db.close()


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=True))
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
