"""A separate calculator answers an export. Inspect and regrade the saved bytes inside Projects."""
from contextlib import closing
import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
H = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))


def paste(file):
    return b"\x1b[200~" + str(file).encode() + b"\x1b[201~"


def exercise(width, height, home):
    library = home / "new library"
    files = home / "June qh files"
    shutil.copytree(ROOT / "examples/experiments", files, ignore=shutil.ignore_patterns("results"))
    path = files / "sidework-experiment.yaml.example"
    source = path.read_bytes()
    answers = home / "qh answers.json"

    def save(label, frame):
        if "EXPERIMENT_FRAMES" in os.environ:
            (Path(os.environ["EXPERIMENT_FRAMES"]) / f"{width}-{label}.txt").write_text(frame)
        return frame

    def enter():
        see("› Snake")
        for _ in range(3):
            key(b"j", "› ")
        key(b"j", "› Run experiment")
        key(b"\r", "Choose YAML")

    def count():
        store = library / "runtime/controller.sqlite"
        with closing(sqlite3.connect(store.as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute("SELECT COUNT(*) FROM experiments").fetchone()[0]

    with H["terminal"](ROOT, library, width, height) as fd:
        see, key = H["controls"](fd, width, height)
        enter()
        key(b"\r", "Paste")
        key(paste(path), ".example")
        key(b"\r", "x Export", "i Import", "Run locally")
        save("review-task", key(b"x\x1b[13u", "Export a task?", "Enter Save task"))
        assert not (files / "results").exists()
        key(b"\x1b", "Run locally")
        key(b"x", "Enter Save task")
        save("task", key(b"\r", "Task saved", "i Import"))
        tasks = list((files / "results").glob("*/task.json"))
        assert len(tasks) == 1 and count() == 0
        job = tasks[0].parent
        subprocess.run([sys.executable, "-I", "-B", str(files / "answer.py"), tasks[0], answers],
                       env={"HOME": str(home)}, check=True, timeout=5)
        data = json.loads(answers.read_bytes())
        data["answers"][0]["output"]["checks"] = 0
        answers.write_text(json.dumps(data))
        # A second export uses the same YAML but a different assignment. Keep the selected target.
        def experiment(*args):
            env = dict(os.environ, SIDEWORK_DATA_DIR=str(library))
            return json.loads(subprocess.check_output([sys.executable, "-B", str(ROOT / "runtime/sidework.py"),
                                                       "experiment", *args], env=env, timeout=5))
        preview = experiment("preview", path)
        other = experiment("export", path, "--digest", preview["digest"], "--key", "4"*32)
        alternate = home / "same task.json"
        subprocess.run([sys.executable, "-I", "-B", str(files / "answer.py"), other["path"], alternate],
                       env={"HOME": str(home)}, timeout=5, check=True)
        key(b"i", "Choose answers")
        key(paste(alternate), "task.json")
        key(b"\r", "different export", "Choose answers")
        key(b"\x15", "▏")
        key(b"q", "q▏")
        key(b"h", "qh▏")
        key(b"\t\x1b[113u", "qhq▏")
        key(paste(answers), "answers.json")
        save("review-answers", key(b"\r", "Import answers?", "2 of 2 ready", "Enter Grade locally"))
        assert count() == 0
        conflict = job / "receipt.json"
        conflict.write_bytes(answers.read_bytes())
        save("reserved", key(b"\r", "reserved", "Choose answers"))
        assert count() == 0 and conflict.read_bytes() == answers.read_bytes()
        conflict.unlink()
        key(b"\r", "Enter Grade locally")
        os.write(fd, paste("Enter\ry"))
        time.sleep(.15)
        assert count() == 0
        answers.write_bytes(answers.read_bytes() + b"\n")
        key(b"\r", "Inputs changed", "Choose answers")
        assert count() == 0
        key(b"\r", "Enter Grade locally")
        key(b"\t\x1b[13u", "Reading list")
        key(b"\t", "Enter Grade locally")
        assert count() == 0
        save("imported", key(b"\r", "2 of 2 graded · 1 matched", "g Regrade", "User-supplied"))
        assert count() == 1
        key(b"\r", "Miss", "Match")
        save("agent", key(b"a", "example-calculator", "Self-reported"))
        key(b"\x1b", "Grading rule")
        key(b"\x1b", "g Regrade")
        original = {p.name: p.read_bytes() for p in job.iterdir()}
        answers.unlink()
        path.unlink()
        save("change-rule", key(b"g\x1b[13u", "Change grading rule?", "Enter Save grade", "0 model calls"))
        assert not list(job.glob("grade-*.json"))
        save("linked", key(b"\r", "2 of 2 graded · 2 matched", "o Original grade"))
        linked = save("linked-pair", key(b"\r", "Issued total only", "check split.", "1,356"))
        if width == 34:
            assert linked.count("Issued 1,356") == 3, linked
        key(b"\x1b", "o Original grade")
        key(b"o", "2 of 2 graded · 1 matched", "g Regrade")
        for name, raw in original.items():
            assert (job / name).read_bytes() == raw
        assert count() == 1

    with H["terminal"](ROOT, library, width, height) as fd:
        see, key = H["controls"](fd, width, height)
        enter()
        key(b"j", "› " + job.name[:6])
        key(b"\r", "1 matched", "g Regrade")
        key(b"g", "View saved grade?", "Enter View saved grade")
        key(b"\r", "2 matched", "o Original grade")
        grade, = job.glob("grade-*.json")
        saved = grade.read_bytes()
        grade.write_bytes(saved + b"\n")
        save("tampered", key(b"\r", "Evidence unavailable"))
        grade.write_bytes(saved)
        key(b"\r", "Issued total only", "Was a miss")
        key(b"\x1b", "2 matched", "o Original grade")
        key(b"\x1b", "1 matched", "g Regrade")
        assert count() == 1
        assert len(list(job.glob("grade-*.json"))) == 1
        key(b"g", "View saved grade?", "Enter View saved grade")
        grade.write_bytes(saved + b" ")
        see("Evidence unavailable")
        grade.write_bytes(saved)
        key(b"\r", "1 matched", "g Regrade")

    # A committed import can outlive the accepting process and the agent that returned it.
    path.write_bytes(source)
    preview = experiment("preview-import", path, alternate)
    code = ("import sys;sys.path.insert(0,sys.argv[1]);"
            "from test_experiment_exchange import stop_import;stop_import(*sys.argv[2:])")
    child = subprocess.run([sys.executable, "-IB", "-c", code, ROOT / "runtime", "before", "import", path,
                            alternate, "--digest", preview["digest"], "--key", "5"*32],
                           env={"PATH": os.environ["PATH"], "HOME": str(home), "SIDEWORK_DATA_DIR": str(library)},
                           capture_output=True, timeout=8)
    assert child.returncode == 73 and not child.stderr
    assert count() == 2 and experiment("show", other["id"])["status"] == "queued"
    received = Path(other["path"]).with_name("received.json")
    assert not received.exists()
    expected = alternate.read_bytes()
    alternate.unlink()
    path.unlink()
    with H["terminal"](ROOT, library, width, height) as fd:
        see, key = H["controls"](fd, width, height)
        enter()
        key(b"j", "› " + other["id"][:6])
        blocker = received.with_name("job-1-attempt-1.json")
        blocker.write_bytes(b"another agent")
        save("held", key(b"\r", "Evidence unavailable", "reserved", "Check again"))
        assert blocker.read_bytes() == b"another agent" and not received.exists()
        blocker.unlink()
        save("queued", key(b"\r", "Queued", "u Resume"))
        save("recovered", key(b"u", "2 of 2 graded · 2 matched", "User-supplied"))
        assert count() == 2 and received.read_bytes() == expected
        assert experiment("show", other["id"])["model_calls"] == 0
    print("PASS", width, "linked grade, cold reopen, restored bytes, no rerun, interrupted import")


for size in ((34, 18), (95, 28)):
    with TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
        exercise(*size, Path(tmp).resolve())
