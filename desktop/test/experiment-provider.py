"""Use the real Projects client with the foreground interception fixture. No credentials or network."""
from contextlib import contextmanager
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
ENTER = b"\x1b[13u"
YES = b"\x1b[121u"


def exercise(width, height, home):
    library = home / "test library"
    files = home / "June qh statements"
    shutil.copytree(ROOT / "examples/experiments", files, ignore=shutil.ignore_patterns("results"))
    path = files / "refunds-luna.yaml"
    original = path.read_bytes()
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "SIDEWORK_DATA_DIR": str(library)}

    def cli(*args):
        data = subprocess.check_output([sys.executable, "-B", str(ROOT / "runtime/sidework.py"),
                                        "experiment", *args], env=env, timeout=6)
        return json.loads(data)

    def save(label, frame):
        if "EXPERIMENT_FRAMES" in os.environ:
            (Path(os.environ["EXPERIMENT_FRAMES"]) / f"{width}-provider-{label}.txt").write_text(frame)
        return frame

    def enter():
        see("› Snake")
        for _ in range(3):
            key(b"j", "› ")
        key(b"j", "› Run experiment")
        key(b"\r", "Choose YAML")

    def none():
        time.sleep(.10)
        assert cli("list") == []
        assert not (files / "results").exists()

    @contextmanager
    def offer(seconds=45, *, stop=None):
        preview = cli("preview", path)
        assert not preview["availability"]["ready"]
        if stop:
            code = ("import sys;sys.path.insert(0,sys.argv[1]);"
                    "from test_experiment_provider import crash_fixture;crash_fixture(*sys.argv[2:])")
            args = ["-c", code, ROOT / "runtime", path, preview["digest"], stop, home / (stop + "-attempts")]
        else:
            args = [ROOT / "runtime/test_experiment_provider.py", path, "--digest", preview["digest"],
                    "--wait-seconds", str(seconds)]
        process = subprocess.Popen([sys.executable, "-IB", *args], env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for _ in range(20):
                info = cli("preview", path)["availability"]
                if info["ready"]:
                    break
                assert process.poll() is None
                time.sleep(.05)
            assert info["ready"] and info["mode"] == "intercepted"
            yield process, info["approval"]
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=4)

    def result(process):
        out, err = process.communicate(timeout=5)
        assert process.returncode == 0 and not err, (process.returncode, err)
        report = json.loads(out)
        assert report["model_calls"] == 0
        return report

    with H["terminal"](ROOT, library, width, height, with_resize=True) as (fd, resize):
        see, key = H["controls"](fd, width, height)
        enter()
        key(b"\r", "Paste")
        key(b"\x1b[200~" + str(path).encode() + b"\x1b[201~", ".yaml")
        preview = save("preview", key(b"\r", "OpenAI · Preview only", "r Refresh", "$0.10"))
        assert "Run locally" not in preview and "Enter Review" not in preview
        os.write(fd, ENTER + YES)
        none()
        save("packets", key(b"d", "Proposed requests", "gpt-6-luna", "store false"))
        key(b"\x1b", "r Refresh")
        # A dead fixture must never lend an old y to a new controller.
        with offer() as (_, abandoned):
            key(b"r", "Enter Review")
            key(b"\r", "y Simulate")
        assert not cli("preview", path)["availability"]["ready"]
        with offer() as (process, current):
            assert current != abandoned
            save("abandoned", key(YES, "r Refresh", "reservation"))
            none()
            assert cli("preview", path)["availability"]["approval"] == current
            key(b"r", "Enter Review")
            key(b"\r", "Esc Disarm")
            key(b"\x1b", "Offer disarmed", "r Refresh")
            assert result(process)["intercepted"] == []
            none()

        with offer() as (process, _):
            save("offer", key(b"r", "Simulated · No API", "Enter Review"))
            save("disarm", key(ENTER + YES, "Simulate this pair?", "y Simulate", "Esc Disarm"))
            none()
            os.write(fd, b"\x1b[200~y\x1b[201~" + ENTER)
            none()
            key(b"\t" + YES, "Reading list")
            key(b"\t", "Enter Review")
            none()
            key(b"\r", "y Simulate")
            resize(width, 9)
            small_see, small_key = H["controls"](fd, width, 9)
            small_see("Enter Review")
            small = save("too-small", small_key(ENTER + YES, "Enlarge", "Esc Back"))
            assert "y Simulate" not in small
            os.write(fd, b"y")
            none()
            resize(width, height)
            see("Enter Review")
            key(b"\r", "Esc Disarm")
            key(b"\x1b", "Offer disarmed", "r Refresh")
            assert result(process)["intercepted"] == []
            none()

        with offer(seconds=3) as (process, _):
            key(b"r", "Enter Review")
            key(b"\r", "y Simulate")
            save("expiry", see("Preview only", "r Refresh"))
            os.write(fd, b"y")
            none()
            assert result(process)["intercepted"] == []

        with offer() as (process, _):
            key(b"r", "Enter Review")
            key(b"\r", "y Simulate")
            path.write_bytes(original + b"\n")
            save("stale", key(b"y", "Inputs changed", "r Refresh"))
            none()
            key(b"\x1b", "Choose YAML")
            assert result(process)["intercepted"] == []
            path.write_bytes(original)

        with offer() as (process, run):
            key(b"\r", "Paste")
            key(b"\x1b[200~" + str(path).encode() + b"\x1b[201~", ".yaml")
            key(b"\r", "Enter Review")
            save("consent", key(b"\r", "y Simulate", "0 model calls", "2024-06-12"))
            os.write(fd, b"\x1b[121;1:2u")
            none()
            save("checked", key(YES + YES, "2 of 2 graded · 0 matched", "Simulated", "g Regrade"))
            summary = result(process)
            assert summary["confirmed_replies"] == len(summary["intercepted"]) == 2
            assert summary["reserved_nano_usd"] == 0
            assert summary["id"] == run and len(cli("list")) == 1
            checked = cli("show", run)
            assert checked["manifest"]["hosted"]["requests"] == summary["intercepted"]
            assert checked["model_calls"] == 0 and checked["backend"] == "intercepted"
            save("pair", key(b"\r", "Numbers ✓", "Evidence ✗", "Numbers ✗", "Evidence ✓"))
            save("attempts", key(b"a", "Requested", "Returned", "completed"))
            key(b"\x1b", "Numbers ✗")
            key(b"\x1b", "g Regrade")
            path.unlink()
            save("rule", key(b"g", "Ignore", "citations.", "Preview · 1 matched"))
            save("linked", key(b"\r", "1 matched", "o Original grade", "0 new model calls"))
            key(b"o", "0 matched", "g Regrade")
            assert cli("show", run) == checked

    with H["terminal"](ROOT, library, width, height) as fd:
        see, key = H["controls"](fd, width, height)
        enter()
        key(b"j", "› " + run[:6], "Simulated")
        save("cold", key(b"\r", "0 matched", "g Regrade"))
        key(b"g", "View saved grade")
        key(b"\r", "1 matched", "o Original")
        key(b"\x1b", "0 matched", "g Regrade")
        altered = files / "results" / run / "job-1-attempt-1.json"
        saved = altered.read_bytes()
        altered.write_bytes(saved + b"\n")
        save("changed", key(b"\r", "Evidence unavailable"))
        altered.write_bytes(saved)
        key(b"\r", "Evidence ✗")
        assert cli("show", run) == checked
        assert len(cli("list")) == 1

    path.write_bytes(original)
    with H["terminal"](ROOT, library, width, height) as fd:
        see, key = H["controls"](fd, width, height)
        enter()
        with offer(stop="loss") as (process, failed):
            key(b"\r", "Paste")
            key(b"\x1b[200~" + str(path).encode() + b"\x1b[201~", ".yaml")
            key(b"\r", "Enter Review")
            key(b"\r", "y Simulate")
            save("interrupted", key(b"y", "No retry", "u Check saved"))
            assert process.communicate(timeout=4) == (b"", b"") and process.returncode == 71
        save("loss", key(b"u", "0 of 2 graded", "Unconfirmed", "Not sent", "No retry", "r New preview"))
        save("loss-pair", key(b"\r", "documents · Unconfirmed", "with-note · Not sent", "No retry"))
        key(b"\x1b", "r New preview")
        key(b"r", "Preview only", "r Refresh")
        report = cli("show", failed)
        assert report["model_calls"] == 0 and report["reserved_attempts"] == 1
        assert report["unresolved_attempts"] == 1 and report["jobs"][1]["attempt"] == 0
        assert (home / "loss-attempts").read_text().splitlines() == report["manifest"]["hosted"]["requests"][:1]
        assert len(cli("list")) == 2

        with offer(stop="claimed") as (process, claimed):
            key(b"r", "Enter Review")
            key(b"\r", "y Simulate")
            save("unstarted", key(b"y", "Queue saved", "u Check saved"))
            assert process.communicate(timeout=4) == (b"", b"") and process.returncode == 71
        save("not-sent", key(b"u", "0 of 2 graded", "Not sent", "No requests sent.", "r New preview"))
        report = cli("show", claimed)
        assert report["reserved_attempts"] == report["confirmed_replies"] == report["model_calls"] == 0
        assert report["status"] == "incomplete" and all(j["attempt"] == 0 for j in report["jobs"])
        assert not (home / "claimed-attempts").exists()
        assert len(cli("list")) == 3
    print("PASS", width, "orphan, disarm, expiry, stale, consent, intercepted regrade, cold reopen, lost reply, stopped before send")


for size in ((34, 18), (95, 28)):
    with TemporaryDirectory() as tmp, patch.dict(os.environ, {"HOME": tmp, "PATH": os.environ["PATH"],
            **{k: os.environ[k] for k in ("EXPERIMENT_FRAMES",) if k in os.environ}}, clear=True):
        exercise(*size, Path(tmp).resolve())
