"""An independent imported pair. Preserve strict, numbers-only and daily spellings across restarts."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
H = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))
RIGHT, LEFT, ENTER = b"\x1b[C", b"\x1b[D", b"\x1b[13u"
DAILY = "refund-daily-case-v2"


def exercise(width, height, home):
    library = home / "check saved results"
    files = home / "June task"
    shutil.copytree(ROOT / "examples/experiments", files, ignore=shutil.ignore_patterns("results"))
    path, reply = files / "refunds-luna.yaml", home / "two answers.json"
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "SIDEWORK_DATA_DIR": str(library)}

    def cli(*args):
        return json.loads(subprocess.check_output([sys.executable, "-B", str(ROOT / "runtime/sidework.py"),
                                                   "experiment", *args], env=env, timeout=6))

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

    def paste(file):
        return b"\x1b[200~" + str(file).encode() + b"\x1b[201~"

    with H["terminal"](ROOT, library, width, height) as fd:
        see, key = H["controls"](fd, width, height)
        enter()
        key(b"\r", "Paste")
        key(paste(path), ".yaml")
        key(b"\r", "Preview only", "x Export")
        key(b"x", "Enter Save task")
        key(b"\r", "Task saved")
        task, = (files / "results").glob("*/task.json")
        run = task.parent.name
        subprocess.run([sys.executable, "-IB", files / "answer.py", task, reply], check=True, env=env, timeout=5)
        data = json.loads(reply.read_bytes())
        for cell in data["answers"][1]["output"]["evidence"]:
            cell["column"] = "Today"
        reply.write_text(json.dumps(data))
        key(b"i", "Choose answers")
        key(paste(reply), "answers.json")
        key(b"\r", "Enter Grade locally")
        save("strict", key(b"\r", "2 of 2 graded · 1 matched", "g Regrade"))
        original = cli("show", run)
        assert original["model_calls"] == 0 and original["passed"] == 1
        strict = save("spelling", key(b"\r", "with-note · Miss", "Today vs today", "1,356"))
        assert "Wrong period" not in strict
        key(b"s", "Source ·")
        source = save("submitted", key(b"\x1b[F", "Today vs today", "· Today ·"))
        assert "Wrong period" not in source
        key(b"\x1b", "Today vs today")
        key(b"\x1b", "g Regrade")
        # The established g then Enter action stays numbers-only.
        key(b"g", "refund-numbers-v1", "→ Daily cells")
        save("numbers", key(b"\r", "o Original grade", "2 matched"))
        key(b"o", "1 matched", "g Regrade")
        prior = {p.name: p.read_bytes() for p in task.parent.iterdir()}
        assert "grade-refund-numbers-v1.json" in prior
        path.unlink()
        reply.unlink()
        key(b"g", "→ Daily cells", "Enter View saved grade")
        key(RIGHT + ENTER, DAILY, "Enter Save grade", "← Numbers only")
        key(LEFT + ENTER, "→ Daily cells", "Enter View saved grade")
        save("preview", key(RIGHT + ENTER, DAILY, "Enter Save grade", "0 model calls"))
        linked = task.parent / ("grade-" + DAILY + ".json")
        time.sleep(1.8)  # The active integrity check must preview the chosen rule too.
        assert not linked.exists()
        save("daily", key(b"\r", "2 of 2 graded · 2 matched", "o Original grade", "Original · 1 matched"))
        pair = save("comparison", key(b"\r", "Was a miss", "6/6 cells", "today and Today"))
        assert pair.count("6/6 cells") == 2
        if width == 34:
            assert pair.count("Issued 1,356") == 3, pair
        key(b"\x1b", "o Original grade")
        key(b"o", "1 matched", "g Regrade")
        assert cli("show", run) == original
        for name, raw in prior.items():
            assert (task.parent / name).read_bytes() == raw

    with H["terminal"](ROOT, library, width, height) as fd:
        see, key = H["controls"](fd, width, height)
        enter()
        key(b"j", "› " + run[:6])
        key(b"\r", "1 matched", "g Regrade")
        other = task.parent / "grade-refund-numbers-v1.json"
        saved_numbers = other.read_bytes()
        other.write_bytes(saved_numbers + b" ")
        held = save("numbers-damaged", key(b"g", "Grade unavailable", "→ Daily cells", "Enter Check again"))
        assert "2 matched" not in held
        key(RIGHT, DAILY, "Enter View saved grade")
        save("reopen", key(b"\r", "o Original grade", "2 matched"))
        assert other.read_bytes() == saved_numbers + b" "
        other.write_bytes(saved_numbers)
        for file in (linked, task.parent / "job-2-attempt-1.json"):
            raw = file.read_bytes()
            file.write_bytes(raw + b" ")
            blocked = save("changed-" + file.stem, key(b"\r", "Evidence unavailable", "Enter Check again"))
            assert "2 matched" not in blocked
            file.write_bytes(raw)
            save("restored-" + file.stem, key(b"\r", "Was a miss", "6/6 cells"))
            key(b"\x1b", "o Original grade", "2 matched")
        key(b"o", "g Regrade", "1 matched")
        assert cli("show", run) == original
        assert [row["id"] for row in cli("list")] == [run]
        assert cli("show", run, "--grade", DAILY)["model_calls"] == 0
    print("PASS", width, "strict, original Enter, arrows, linked grade, return, damage, recovery, no new requests")


for size in ((34, 18), (95, 28)):
    with TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
        exercise(*size, Path(tmp).resolve())
