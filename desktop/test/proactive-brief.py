"""Exercise the awake controller, a local timer check and the real reader offline."""

from contextlib import closing
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PTY = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))
sys.path.insert(0, str(ROOT / "s3jobs"))
import feed


CHECK = """
import json, time
start = time.time()
samples = []
for _ in range(125):
    before = time.monotonic()
    time.sleep(.1)
    samples.append(time.monotonic() - before)
assert min(samples) >= .095 and max(samples) < 1
print(json.dumps(dict(start=start, end=time.time(), samples=len(samples))))
"""

# Only the disposable controller sees this Python startup module. Without it the
# backend stays disabled. No provider or network access is needed for the test.
SOURCE = r"""
import io, json, os, sys, time, urllib.request
from pathlib import Path

def reply(request, timeout):
    assert request.full_url == "https://mcp.exa.ai/mcp"
    assert json.loads(request.data)["params"]["arguments"]["query"].endswith("Night sky")
    with (Path(os.environ["SIDEWORK_DATA_DIR"]) / "requests").open("a") as log:
        print(time.time(), file=log)
    text = "Title: Sky atlas\nURL: https://example.org/atlas"
    return io.BytesIO(json.dumps({"id": 3, "result": {"content": [{"text": text}]}}).encode())

def offline(event, args):
    if event == "socket.connect":
        raise AssertionError("Network access in an offline test")

sys.addaudithook(offline)
if sys.argv[0].endswith("feed.py") and sys.argv[1:2] == ["tick"]:
    urllib.request.urlopen = reply
    os.environ["SIDEWORK_FEED_BACKEND"] = "local"
"""


def runtime(*args):
    return json.loads(subprocess.check_output(
        [sys.executable, "-B", "runtime/sidework.py", *args], cwd=ROOT, timeout=6,
    ))


def wait_for(condition, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(.05)
    raise AssertionError("Timed out waiting for the local controller")


def exercise(folder, db, width, height):
    project = folder / "project"
    project.mkdir()
    (project / "check.py").write_text(CHECK)
    (folder / "sitecustomize.py").write_text(SOURCE)
    runtime("configure", "Timer", str(project), "--task", "Check timer",
            "--file", "check.py", "--check", "check.py", "--backend", "local")
    job = runtime("run", "Timer", "--key", "once")["id"]

    def press(key, expected):
        if key:
            os.write(fd, key)
        return PTY["read_frame"](fd, width, height, lambda f: expected in " ".join(f.split()))

    controller = subprocess.Popen(
        [sys.executable, "-B", "runtime/sidework.py", "serve", "--interval", "0.1"],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(folder)),
    )
    try:
        wait_for(lambda: any(e["phase"] == "worker-start" for e in runtime("show", job)["events"]))
        with PTY["terminal"](ROOT, folder, width, height) as fd:
            press(b"", "Check timer")
            press(b"\t", "Earthrise")
            press(b"\r", "o original")
            before = press(b"\x1b[F", "under the clouds")
            slot = int(time.time()) + 1
            feed.follow(db, "Night sky", "daily", slot)
            wait_for(lambda: db.execute("SELECT 1 FROM briefs WHERE status='ready'").fetchone())
            after = press(b"", "1 new article · Esc to list")
            visible = time.time()
            assert before.splitlines()[2:-3] == after.splitlines()[2:-3], after
            assert after.count("1 new article") == 1 and "o original" in after.splitlines()[-1]
            assert runtime("show", job)["status"] == "running"
            inbox = press(b"\x1b", "Reading list")
            assert "Sky atlas" in inbox and "› ✓ Apollo" in inbox, inbox
            if "Why stars leave arcs" in inbox.split("Sky atlas")[0]:
                press(b"j", "Included sample")
            press(b"j", "› Sky atlas")
            press(b"\r", "example.org/atlas")
        wait_for(lambda: runtime("show", job)["status"] == "ready", timeout=15)
        checked = runtime("show", job, "--verify-source")
        assert checked["verified_source"] and len(runtime("runs")) == 1
        assert sum(e["phase"] == "worker-start" for e in checked["events"]) == 1
        timing = json.loads(checked["result"])
        assert timing["samples"] == 125
        receipt, = feed.show(db)["briefs"]
        assert receipt["slot"] == slot and receipt["new_urls"] == ["https://example.org/atlas"]
        with PTY["terminal"](ROOT, folder, width, height) as fd:
            press(b"", "Check timer")
            reopened = press(b"\t", "Sky atlas")
            assert reopened.count("Sky atlas") == 1
            assert "new article" not in press(b"\r", "o original")
        assert feed.show(db)["briefs"] == [receipt] and controller.poll() is None
        dispatched, = map(float, (folder / "requests").read_text().splitlines())
        assert timing["start"] < slot <= dispatched <= visible < timing["end"]
        assert visible - dispatched <= 7
        print(f"PASS {width}×{height} · one dispatch to badge in {visible-dispatched:.3f}s"
              " · paragraph, selection, open, reopen and local Project verified")
    finally:
        controller.terminate()
        try:
            controller.wait(timeout=25)
        except subprocess.TimeoutExpired:
            controller.kill()
            controller.wait()
            raise


if __name__ == "__main__":
    for width, height in [(34, 18), (95, 28)]:
        with tempfile.TemporaryDirectory() as folder:
            env = dict(HOME=folder, SIDEWORK_DATA_DIR=folder, PATH=os.environ["PATH"],
                       SIDEWORK_FEED_BACKEND="offline", PYTHONDONTWRITEBYTECODE="1")
            with patch.dict(os.environ, env, clear=True), closing(feed.connect()) as db:
                exercise(Path(folder), db, width, height)
