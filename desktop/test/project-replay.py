"""Exercise a confirmed replay in a live terminal while a newer source arrives."""

import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "s3jobs"))
import project
from research_worker import collect


def capture(root, minors, partial=False, django6_minors=None):
    def page(url):
        series = "6.0" if "/6.0/" in url else "5.2"
        if partial and series == "6.0":
            raise TimeoutError("fixture publisher unavailable")
        supported = django6_minors if series == "6.0" and django6_minors else minors
        return f"<p>Django {series} supports Python {supported}.</p>".encode()
    record = collect(project.DEFAULT_SCRIPT.read_text(), page)
    folder = root / "research/snapshots" / str(uuid4())
    project.new_file(folder / "snapshot.json", {"record": record, "backend": "local", "locator": None})
    return folder, record


def replay(root, folder):
    out = root / "research/results" / (str(uuid4()) + ".json")
    subprocess.run([sys.executable, str(ROOT / "s3jobs/project.py"), "replay", "--snapshot", str(folder),
                    "--rule", "3.11", "--rule", "3.12", "--out", str(out)],
                   check=True, stdout=subprocess.DEVNULL)
    return out


def main(root):
    a, record_a = capture(root, "3.11 and 3.12", django6_minors="3.12")
    capture(root, "3.10")
    replay(root, a)
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 42, 128, 0, 0))
    proc = subprocess.Popen(["node", "desktop/main.mjs"], cwd=ROOT, stdin=slave, stdout=slave, stderr=slave,
                            env={**os.environ, "TERM": "xterm-256color", "CI": "false", "FORCE_COLOR": "0",
                                 "SIDEWORK_DATA_DIR": str(root)}, start_new_session=True)
    os.close(slave)
    raw = bytearray()

    def wait_for(text, timeout=8):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if text in re.sub(rb"\x1b\[[?\d;:]*[a-zA-Z~]", b"", raw).decode(errors="replace"):
                return
            if select.select([master], [], [], 0.1)[0]:
                raw.extend(os.read(master, 65536))
        raise AssertionError(f"Missing {text!r} in terminal: {bytes(raw[-800:])!r}")

    try:
        wait_for("Django eligibility")
        os.write(master, b"\r")
        wait_for("Current evidence")
        wait_for("r rerun on saved sources")
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 42, 34, 0, 0))
        os.kill(proc.pid, signal.SIGWINCH)
        wait_for("r rerun rule")
        raw.clear()
        os.write(master, b"r")
        wait_for("Original Python 3.11 + 3.12")
        wait_for("Replay Python 3.12")
        wait_for("Enter run · n cancel")
        raw.clear()
        os.write(master, b"n")
        wait_for("r rerun rule")
        assert len(list((root / "research/results").glob("*.json"))) == 1
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 42, 128, 0, 0))
        os.kill(proc.pid, signal.SIGWINCH)
        os.write(master, b"\x1b")
        raw.clear()
        wait_for("Daily project brief")
        os.write(master, b"r")
        wait_for("Enter run")
        # Let the active polling cycle see C. Confirmation must still use A and its rule.
        capture(root, "3.13")
        time.sleep(4)
        raw.clear()
        os.write(master, b"\r")
        wait_for("Replayed · 0 new source calls")
        results = sorted((root / "research/results").glob("*.json"), key=lambda p: p.stat().st_mtime_ns)
        result = json.loads(results[-1].read_bytes())
        assert result["snapshotId"] == record_a["snapshotId"], (result["snapshotId"], record_a["snapshotId"])
        assert result["rule"] == ["3.12"] and result["eligible"] == ["5.2.8", "6.0"]
        raw.clear()
        os.write(master, b"\r")
        wait_for("Current evidence")
        wait_for("Replay · 0 new source calls")
        wait_for("Eligible releases: 5.2.8, 6.0")
        wait_for("Earlier on these sources: Python 3.11 + 3.12 → Django 5.2.8")
        os.write(master, b"]")
        wait_for("Open Django 6.0")
        os.write(master, b"\x1b")
        capture(root, "3.12", partial=True)
        wait_for("1 of 2 sources checked")
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 18, 34, 0, 0))
        raw.clear()
        os.kill(proc.pid, signal.SIGWINCH)
        wait_for("Django · Incomplete")
        wait_for("1 of 2 sources checked")
        assert b"No project checks yet." not in raw
        raw.clear()
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 42, 128, 0, 0))
        os.kill(proc.pid, signal.SIGWINCH)
        wait_for("1 of 2 sources checked")
        raw.clear()
        os.write(master, b"\r")
        wait_for("fixture publisher unavailable")
        os.write(master, b"p")
        wait_for("Previous complete result")
        wait_for("5.2.8, 6.0")
        os.write(master, b"q")
        end = time.monotonic() + 4
        while proc.poll() is None and time.monotonic() < end:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    os.read(master, 65536)
                except OSError:
                    break
        assert proc.wait(timeout=2) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)
        os.close(master)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        main(Path(temp))
    print("Ink replay pinned A across two newer snapshots; selected second source; reopened previous complete evidence.")
