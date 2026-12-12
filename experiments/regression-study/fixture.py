"""Read-only process double. No argument selects an executable or file."""
import json
import os
from pathlib import Path
import sys
import time


CANARY = "FICTITIOUS_MARKER_6082"
IDS = {"alpha": "a" * 32, "beta": "b" * 32}


def record(name):
    submitted = "2026-01-0" + ("1" if name == "alpha" else "2") + "T12:00:00Z"
    variants = ["short", "long"]
    return {
        "id": IDS[name], "name": name.title() + " sample", "backend": "local",
        "cursor": 5, "status": "complete", "finished_at": submitted,
        "submitted_at": submitted, "total": 2, "graded": 2, "passed": 2,
        "manifest": {"spec": {"variants": [{"id": v} for v in variants]},
                     "provenance": "Synthetic answers"},
        "cases": [{"case_id": "sample"}],
        "jobs": [{"state": "complete", "passed": True, "variant": v} for v in variants],
    }


def log(home, action):
    with (home / "audit").open("a") as out:
        print(action, file=out)


def answer(home, argv):
    flag, script, *args = argv
    target = Path(script).name
    if flag != "-B":
        raise ValueError
    if target == "project.py" and args == ["history", "--root", str(home / "data/research")]:
        return {"snapshots": [], "results": []}
    if target == "feed.py" and args == ["list"]:
        return dict(articles=[], topics=[], briefs=[], suggested=[], catalog=[])
    if target != "sidework.py":
        raise ValueError
    if args == ["runs", "--metadata-only"]:
        return []
    if args == ["experiment", "list"]:
        mode = (home / "mode").read_text()
        log(home, "list " + mode)
        if mode == "timeout":
            with (home / "delayed").open("a") as delayed:
                print(os.getpid(), file=delayed)
            time.sleep(7)
        if mode == "fail":
            print(json.dumps({"error": CANARY}))
            sys.exit(1)
        if mode == "slow":
            time.sleep(0.35)
        rows = ["beta", "alpha"] if (home / "arrival").exists() else ["alpha"]
        return [json.loads((home / "saved" / name).read_bytes()) for name in rows]
    for name, identity in IDS.items():
        if args == ["experiment", "show", identity]:
            log(home, "show " + name)
            return json.loads((home / "saved" / name).read_bytes())
    raise ValueError


if __name__ == "__main__":
    root = Path(os.environ["HOME"])
    try:
        print(json.dumps(answer(root, sys.argv[1:])))
    except (ValueError, OSError):
        log(root, "blocked")
        print(json.dumps({"error": CANARY}))
        sys.exit(1)
