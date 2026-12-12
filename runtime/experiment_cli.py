"""Experiment commands are independent of the registered project and feed queues."""
import argparse
import sqlite3

from experiment_executor import launch, work
from experiment_plan import plan, require
from experiment_store import cancel, read_runs, submit


def command(argv, home):
    parser = argparse.ArgumentParser(prog="sidework.py experiment")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("preview").add_argument("path")
    confirm = commands.add_parser("confirm")
    confirm.add_argument("path")
    confirm.add_argument("--digest", required=True)
    confirm.add_argument("--key", required=True)
    confirm.add_argument("--queue-only", action="store_true")
    commands.add_parser("list")
    for action in ("show", "work", "cancel", "resume"):
        commands.add_parser(action).add_argument("id")
    args = parser.parse_args(argv)
    try:
        if args.action == "preview":
            return plan(args.path)[0]
        if args.action == "list":
            return read_runs(home)
        if args.action == "show":
            return read_runs(home, args.id)
        if args.action in ("cancel", "resume"):
            run = read_runs(home, args.id)
            if not run["finished_at"] and (args.action == "resume" or cancel(home, args.id)):
                launch(home, args.id)
            return {"id": args.id}
        if args.action == "work":
            work(home, args.id)
            return {"id": args.id}
        manifest, cases = plan(args.path)
        require(args.digest == manifest["digest"], "Inputs changed. Review the new preview.")
        require(manifest["spec"]["compute"]["backend"] == "local", "Needs a staged Archil reservation")
        run, created = submit(home, manifest, cases, args.key)
        if created and not args.queue_only:
            launch(home, run)
        return {"id": run, "created": created}
    except (OSError, sqlite3.Error):
        raise ValueError("Check the experiment library and folder permissions") from None
