"""Run a single-node acceptance experiment in a temporary directory."""

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory


SCRIPT = Path(__file__).resolve()
SCHEMA = """
    CREATE TABLE runs (
        id INTEGER PRIMARY KEY,
        submit_key TEXT UNIQUE NOT NULL,
        inputs TEXT NOT NULL,
        attempt INTEGER NOT NULL DEFAULT 0,
        accepted_path TEXT,
        accepted_sha256 TEXT,
        CHECK ((accepted_path IS NULL) = (accepted_sha256 IS NULL))
    )
"""


def child(action, *args):
    with sqlite3.connect("controller.sqlite") as db:
        if action == "submit":
            key, inputs = args
            db.execute(
                "INSERT INTO runs(submit_key, inputs) VALUES (?, ?) "
                "ON CONFLICT(submit_key) DO NOTHING", (key, inputs)
            )
            run, original = db.execute(
                "SELECT id, inputs FROM runs WHERE submit_key=?", (key,)
            ).fetchone()
            return {"run": run} if inputs == original else {"error": "key conflict"}

        if action == "claim":
            run, previous = args
            changed = db.execute(
                "UPDATE runs SET attempt=attempt+1 "
                "WHERE id=? AND attempt=? AND accepted_path IS NULL", (run, previous)
            ).rowcount
            return {"claimed": changed}

        if action == "execute":
            run, attempt = args
            inputs, = db.execute("SELECT inputs FROM runs WHERE id=?", (run,)).fetchone()
            path = Path(f"run-{run}-attempt-{attempt}.json")
            with path.open("x") as artifact:
                json.dump({"sum": sum(json.loads(inputs))}, artifact)
            return {"artifact": str(path)}

        if action == "accept":
            run, attempt, failpoint = args
            path = Path(f"run-{run}-attempt-{attempt}.json")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            changed = db.execute(
                "UPDATE runs SET accepted_path=?, accepted_sha256=? "
                "WHERE id=? AND attempt=? AND accepted_path IS NULL", (str(path), digest, run, attempt)
            ).rowcount
            if failpoint != "normal" and changed != 1:
                raise RuntimeError("fault injection did not reach an eligible acceptance")
            if failpoint == "before-commit":
                os._exit(81)
            db.commit()
            if failpoint == "after-commit":
                os._exit(82)
            return {"accepted": changed}

        if action == "card":
            run, = args
            path, digest = db.execute(
                "SELECT accepted_path, accepted_sha256 FROM runs WHERE id=?", (run,)
            ).fetchone()
            if path is None:
                return {"ready": False}
            try:
                data = Path(path).read_bytes()
            except FileNotFoundError:
                return {"ready": False, "error": "missing artifact"}
            if hashlib.sha256(data).hexdigest() != digest:
                return {"ready": False, "error": "artifact changed"}
            return {"ready": True, "source": path, "result": json.loads(data)}

    raise ValueError(action)


def exercise(directory):
    events = []
    with sqlite3.connect(Path(directory) / "controller.sqlite") as db:
        db.execute(SCHEMA)

    def step(action, args, expected, exit_code=0):
        with subprocess.Popen(
            [sys.executable, str(SCRIPT), action, *args],
            cwd=directory, stdout=subprocess.PIPE, text=True
        ) as process:
            stdout, _ = process.communicate(timeout=10)
        observation = json.loads(stdout) if stdout else None
        if (process.returncode, observation) != (exit_code, expected):
            raise RuntimeError(f"{action} {args}: exit {process.returncode}, {observation!r}")
        events.append({
            "step": action, "args": args, "pid": process.pid,
            "exit": process.returncode, "observed": observation,
        })

    step("submit", ["refresh", "[11,7]"], {"run": 1})
    step("submit", ["refresh", "[11,7]"], {"run": 1})
    step("submit", ["refresh", "[11,9]"], {"error": "key conflict"})
    step("claim", ["1", "0"], {"claimed": 1})
    step("execute", ["1", "1"], {"artifact": "run-1-attempt-1.json"})
    step("accept", ["1", "1", "before-commit"], None, exit_code=81)
    step("card", ["1"], {"ready": False})
    step("claim", ["1", "1"], {"claimed": 1})
    step("accept", ["1", "1", "normal"], {"accepted": 0})
    step("card", ["1"], {"ready": False})
    step("execute", ["1", "2"], {"artifact": "run-1-attempt-2.json"})
    step("accept", ["1", "2", "after-commit"], None, exit_code=82)
    ready = {"ready": True, "source": "run-1-attempt-2.json", "result": {"sum": 18}}
    step("card", ["1"], ready)
    step("claim", ["1", "2"], {"claimed": 0})
    step("accept", ["1", "2", "normal"], {"accepted": 0})
    step("card", ["1"], ready)
    accepted = Path(directory) / ready["source"]
    accepted.write_text('{"sum": 19}')
    step("card", ["1"], {"ready": False, "error": "artifact changed"})
    accepted.unlink()
    step("card", ["1"], {"ready": False, "error": "missing artifact"})
    return {"scope": "local process exit", "python": sys.version.split()[0],
            "sqlite": sqlite3.sqlite_version, "events": events}


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory() as scratch:
            print(json.dumps(exercise(scratch), indent=2))
    else:
        print(json.dumps(child(*sys.argv[1:])))
