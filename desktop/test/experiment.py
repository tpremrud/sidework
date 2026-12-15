"""Walk through the real Projects route in an integrated checkout at both terminal widths."""
import json
import os
from pathlib import Path
import runpy
import select
import shutil
import sqlite3
import time
from unittest.mock import patch
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
H = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))


def exercise(width, height, folder):
    home = folder / "temporary home"
    home.mkdir()
    library = home / "independent library"
    os.environ["HOME"] = str(home)
    inputs = folder / "June historical qh records"
    shutil.copytree(ROOT / "examples/experiments", inputs)
    path = inputs / "sidework-experiment.yaml.example"

    def wait(label, *words):
        frame = H["read_frame"](fd, width, height, lambda f: all(w in f for w in words))
        if label and "EXPERIMENT_FRAMES" in os.environ:
            (Path(os.environ["EXPERIMENT_FRAMES"]) / f"{width}-{label}.txt").write_text(frame)
        return frame

    def key(key, label, *words):
        os.write(fd, key)
        return wait(label, *words)

    def wait_for_badge():
        received = bytearray()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            received.extend(os.read(fd, 65536))
            clean = H["CSI"].sub(b"", received).decode(errors="replace").replace("\r", "")
            screen = clean[clean.rfind("  SideWork"):]
            if "Projects•" in screen and "Earthrise" in screen and "Reading list" in screen:
                return
        raise AssertionError("Background completion did not signal in Explore")

    def saved_runs():
        total = 0
        for file in library.rglob("controller.sqlite"):
            with sqlite3.connect(file.as_uri() + "?mode=ro", uri=True) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='experiments'").fetchone():
                    total += db.execute("SELECT count(*) FROM experiments").fetchone()[0]
        return total

    def open_launcher():
        wait("entry", "› Snake", "Enter View restore")
        for _ in range(3):
            key(b"j", None, "› ")
        key(b"j", "selected", "› Run experiment")
        key(b"\r", "choose", "Choose YAML")

    # Hold the first real read until the local controller has saved the receipt.
    # A fast job may finish before the view has created a poll timer.
    delayed = folder / "slow response"
    delayed.write_text("""#!/bin/sh
if [ "$3" = experiment ] && [ "$4" = show ]; then
    tries=0
    while [ ! -f "$HOME/../June historical qh records/results/$5/receipt.json" ] && [ "$tries" -lt 50 ]; do
        sleep 0.05
        tries=$((tries+1))
    done
fi
exec python3 "$@"
""")
    delayed.chmod(0o700)
    with patch.object(H["sys"], "executable", str(delayed)), H["terminal"](ROOT, library, width, height) as fd:
        open_launcher()
        key(b"e", "example", "Local · Numeric replay", "0 model calls", "$0.00")
        key(b"\x1b", None, "Choose YAML")
        key(b"\r", "edit", "Paste")
        key(b"q", None, "q▏")
        key(b"h", None, "qh▏")
        key(b"\t\x1b[113u", None, "qhq▏")
        key(b"\x1b[200~" + str(path).encode() + b"\x1b[201~", "pasted", ".example")
        key(b"\r", "preview", "Run locally", "0 model calls")
        key(b"\t\x1b[13u", "switched", "Reading list")
        key(b"\t", "returned", "Run locally")
        assert saved_runs() == 0
        assert not list(library.rglob("experiment-*.lock"))
        assert not (inputs / "results").exists()
        os.write(fd, b"\x1b[200~Enter\ry\x1b[201~")
        time.sleep(0.15)
        assert saved_runs() == 0
        key(b"d\x1b[13u", "preview-files", "Reads")
        key(b"\x1b", None, "Run locally")
        key(b"\x1b[27u\x1b[13u", "cancel", "Choose YAML")
        assert saved_runs() == 0
        assert not list(library.rglob("experiment-*.lock"))
        assert not (inputs / "results").exists()
        key(b"\r", None, "Paste")
        key(b"\x1b[200~" + str(path).encode() + b"\x1b[201~", None, ".example")
        key(b"\r", None, "Run locally")
        os.write(fd, b"\r\r")
        wait("submitting", "Saving this run")
        os.write(fd, b"\t")
        wait_for_badge()
        key(b"\t", "complete", "Reference · Issued 1,356", "2 of 2", "Inspect")
        pair = key(b"\r", "pair", "1,396", "1,366", "1,356")
        assert "Grading rule" in pair and "counts once" in pair
        assert "↑↓ More" not in pair
        key(b"s", "source", "224", "1,066", "29", "37", "Daily Treasury Statement", "Tables II and V")
        key(b"\x1b", None, "1,396")
        key(b"\x1b", None, "Inspect")
        key(b"d", "details", "Started", "Finished")
        key(b"\x1b", None, "Inspect")
        key(b"\t", "explore", "Reading list")
        key(b"\t", None, "Inspect")
    files = list((inputs / "results").glob("*/receipt.json"))
    assert len(files) == 1, files
    assert saved_runs() == 1
    receipt = json.loads(files[0].read_bytes())
    assert receipt["model_calls"] == 0 and receipt["graded"] == 2 and receipt["passed"] == 0
    assert [j["answer"]["issued"] for j in receipt["jobs"]] == [1396, 1366]
    assert all(j["reference"] == {"eft": 1290, "checks": 66, "issued": 1356} for j in receipt["jobs"])
    original = files[0].read_bytes()
    with H["terminal"](ROOT, library, width, height) as fd:
        open_launcher()
        key(b"j\x1b[13u", "history", "› " + receipt["id"][:6])
        key(b"\r", "reopen", receipt["id"][:6], "1,356")
        # Opening a finished record has no progress to announce.
        returned = key(b"\t", "reopened-reader", "Reading list")
        assert "Projects•" not in returned
        key(b"\t", None, receipt["id"][:6], "1,356")
        key(b"r", None, "Run locally")
        answers = inputs / "refunds.jsonl"
        before = answers.read_bytes()
        answers.write_bytes(before + b"\n")
        problem = key(b"\r", "invalid-confirm", "Inputs changed", "r Refresh preview")
        assert "View result" not in problem
        key(b"r", None, "Refresh preview", "JSONL")
        answers.write_bytes(before)
        key(b"r", None, "Run locally", "Numeric replay")
        assert saved_runs() == 1
        yaml = path.read_text()
        changed = yaml.replace("Recheck the two June answers", "Changed check").replace("max_parallel: 2", "max_parallel: 1")
        path.write_text(changed)
        stale = key(b"\r", "changed", "Inputs changed", "r Refresh preview")
        assert "Run locally" not in stale
        path.write_text("name: bad\n")
        key(b"r", "invalid-reload", "Refresh preview", "Check")
        path.write_text(changed)
        key(b"r\x1b[13u", "refreshed", "Changed check", "Up to 1", "Run locally")
        assert saved_runs() == 1
        path.write_text(yaml)
        key(b"\x1b", None, "Choose YAML")
    assert list((inputs / "results").glob("*/receipt.json")) == files
    assert saved_runs() == 1
    assert files[0].read_bytes() == original
    print("PASS", width, receipt["id"], "graded", receipt["graded"], "matched", receipt["passed"])


for width, height in [(34, 18), (95, 28)]:
    with TemporaryDirectory() as directory:
        exercise(width, height, Path(directory).resolve())
