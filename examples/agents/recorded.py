"""Answer just the matching June export with two recorded results. No model calls."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys

PAIR = Path(__file__).resolve().with_name("luna-pair.json")
PAIR_HASH = "0db267611a2d6929398886ef28d9b627a753d3c4b6c0ccd0e08e048ef1368dc0"
# All fixed fields including both prompts and schemas. Recompute run-specific hashes below.
TASK_HASH = "b95a34f3307e3a86f93709dff5102370c50258fb004b1d9243432a0861b191e2"


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError
    return dict(pairs)


def small_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError
        raw = f.read(65537)
        if not raw or len(raw) > 65536:
            raise ValueError
        return raw


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(encoded).hexdigest()


def recorded(raw):
    task = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if type(task) is not dict or not re.fullmatch("[0-9a-f]{32}", task.get("run", "")):
        raise ValueError
    run = task.pop("run")
    if type(task.get("items")) is not list or len(task["items"]) != 2:
        raise ValueError
    inputs = []
    for item in task["items"]:
        if type(item) is not dict:
            raise ValueError
        checksum = item.pop("input_sha256", None)
        if digest([run, task.get("task"), item]) != checksum:
            raise ValueError
        inputs.append(checksum)
    saved = small_file(PAIR)
    if digest(task) != TASK_HASH or sha256(saved).hexdigest() != PAIR_HASH:
        raise ValueError
    returned = []
    for item, checksum, entry in zip(task["items"], inputs, json.loads(saved), strict=True):
        if item["variant"] != entry["variant"]:
            raise ValueError
        timestamp = datetime.now(timezone.utc).isoformat()
        returned.append(dict(id=item["id"], input_sha256=checksum, status="answered",
                             started_at=timestamp, finished_at=timestamp, output=entry["answer"]))
    return dict(version="sidework.answers/1", producer="recorded-replay", run=run,
                task_sha256=sha256(raw).hexdigest(), answers=returned)


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: recorded.py task.json NEW_FILE.json")
    task, target = map(Path, sys.argv[1:])
    if task.parent.samefile(target.parent):
        raise ValueError
    bundle = recorded(small_file(task))
    with os.fdopen(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
        json.dump(bundle, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, RecursionError, OSError):
        raise SystemExit("Use the unchanged June Luna export and a new file in a separate folder.") from None
