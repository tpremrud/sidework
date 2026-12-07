"""One producer or one consumer invocation of the D0 publication experiment."""

import hashlib
import json
import os
from pathlib import Path
import sys


def write_synced(path, content):
    with path.open("xb") as output:
        output.write(content)
        output.flush()
        os.fsync(output.fileno())


def produce(attempt, payload, stop_before_manifest):
    attempt.mkdir()
    write_synced(attempt / "records.json", payload)
    if stop_before_manifest:
        sys.exit(41)
    manifest = {
        "schema": 1,
        "attempt": attempt.name,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size": len(payload),
    }
    scratch = attempt / "manifest.pending"
    write_synced(scratch, json.dumps(manifest).encode())
    scratch.rename(attempt / "manifest.json")


def consume(attempt):
    try:
        manifest = json.loads((attempt / "manifest.json").read_bytes())
    except FileNotFoundError:
        sys.exit("no manifest")
    payload = (attempt / "records.json").read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    if manifest != {"schema": 1, "attempt": attempt.name, "sha256": digest, "size": len(payload)}:
        sys.exit("manifest mismatch")
    values = json.loads(payload)["values"]
    print(json.dumps({"sha256": digest, "count": len(values), "sum": sum(values)}))


if __name__ == "__main__":
    role, path, *args = sys.argv[1:]
    if role == "consume":
        consume(Path(path))
    elif role in {"produce", "interrupt"}:
        produce(Path(path), args[0].encode(), role == "interrupt")
    else:
        sys.exit("unknown role")
