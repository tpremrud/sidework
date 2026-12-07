"""One role of the synthetic Snake project experiment, run in a fresh process."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    temporary = path.with_suffix(".partial")
    with temporary.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.rename(path)


def verified_sources(root, expected):
    manifest = json.loads((root / "inputs.json").read_text())
    if manifest != expected:
        raise ValueError("Input manifest differs from the submission")
    for revision, files in expected.items():
        for name, checksum in files.items():
            if digest((root / revision / name).read_bytes()) != checksum:
                raise ValueError(f"Input changed: {revision}/{name}")
    return manifest


def run(role, root, payload):
    if role == "stage":
        root.mkdir()
        checksums = {}
        for revision, files in payload.items():
            directory = root / revision
            directory.mkdir()
            checksums[revision] = {}
            for name, contents in files.items():
                data = contents.encode()
                (directory / name).write_bytes(data)
                checksums[revision][name] = digest(data)
        write_json(root / "inputs.json", checksums)
        return checksums

    verified_sources(root, payload["inputs"])
    result_path = root / "wall-check.json"
    if role == "read":
        data = result_path.read_bytes()
        receipt = json.loads((root / "completed.json").read_text())
        if digest(data) != receipt["sha256"] or receipt != payload["receipt"]:
            raise ValueError("Saved result differs from the submitted receipt")
        return json.loads(data)

    if role != "test":
        raise ValueError(role)
    outcomes = {}
    for revision in payload["inputs"]:
        folder = root / revision
        handoff = json.loads((folder / "handoff.json").read_text())
        if (handoff["test_file"], handoff["check"]) != ("test_snake.py", "test_right_wall_collision"):
            raise ValueError("Unsupported check in the synthetic handoff")
        proc = subprocess.run(
            [sys.executable, "-B", "-c",
             "from test_snake import test_right_wall_collision; test_right_wall_collision()"],
            cwd=folder, capture_output=True, text=True, timeout=5,
        )
        outcomes[revision] = {
            "check": handoff["check"], "test_exit": proc.returncode,
            "detail": proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "passed",
            "program_sha256": payload["inputs"][revision]["snake.py"],
        }
    write_json(result_path, outcomes)
    receipt = {"sha256": digest(result_path.read_bytes()), "file": result_path.name}
    write_json(root / "completed.json", receipt)
    return receipt


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], Path(sys.argv[2]), json.loads(sys.argv[3]))))
