"""View verified comparisons without changing the engine that sealed the original results."""

from contextlib import closing
import json
import os
from pathlib import Path
import sys

if sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import compare
import comparison_policy
import comparison_repair
from comparison_store import database, encode, lookup, read, require, sha


def repairs(db, run):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='codex_repairs'"
    ).fetchone():
        return []
    tasks = []
    for task in db.execute(
        "SELECT * FROM codex_repairs WHERE run=? ORDER BY rowid DESC", (run,)
    ):
        try:
            key = task["pair"]
            raw = read(compare.pair_path(key), 1 << 20)
            require(sha(raw) == key, "Repair request changed.")
            pair = json.loads(raw)
            require(pair["run"] == run, "Different repair.")
            state = comparison_repair.result(task, pair)
            tasks.append(
                dict(
                    phase=state["phase"],
                    pair=key,
                    receipt=pair["receipt"],
                    loss=pair["loss"]["id"],
                    pin=pair["pin"]["id"],
                    rule=pair["rule"],
                    candidate=pair["candidate"],
                )
            )
        except (ValueError, KeyError, TypeError, OSError):
            tasks.append({"phase": "unavailable"})
    return tasks


def review(run, rule, candidate):
    with closing(database()) as db:
        view = compare.show(db, run, rule, candidate)
        if view["status"] != "complete":
            return view
        _, plan = lookup(db, run)
        comparison_policy.decorate(view, plan)
        view["repairs"] = repairs(db, run)
        if plan["backend"] == "archil":
            view["available_phases"] = comparison_repair.available_phases(plan, run)
        if view.get("cloud"):
            # Read only saved reports. Never regrade or contact a worker on inspection.
            history = []
            for key in (plan["parent"], run):
                if not key:
                    continue
                _, snapshot = lookup(db, key)
                for (name,) in db.execute(
                    "SELECT rule FROM grades WHERE run=? ORDER BY rowid", (key,)
                ):
                    _, report = compare.report(db, key, snapshot, name)
                    cloud = report.get("cloud")
                    require(
                        cloud and cloud["scope"] == view["cloud"]["scope"],
                        "Check the recorded Disk series.",
                    )
                    history.append({"phase": name, "cloud": cloud})
            view["history"] = history
        return view


def main():
    args = compare.arguments()
    if args.action == "list":
        view = compare.history()
        if view["runs"]:
            with closing(database()) as db:
                for row in view["runs"]:
                    # History entries are reminders. Opening rechecks their evidence.
                    row["repairs"] = [item["phase"] for item in repairs(db, row["run"])]
        return view
    require(args.action == "show", "Only list and show are supported.")
    return review(args.run, args.rule, args.candidate)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(encode(main()) + b"\n")
    except Exception as exc:
        message = (
            str(exc) if type(exc) is ValueError else "Check the recorded comparison."
        )
        print(json.dumps(dict(error=message[:180])))
        sys.exit(1)
