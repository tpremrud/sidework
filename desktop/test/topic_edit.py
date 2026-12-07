"""Exercise Explore's topic editor against persisted subscriptions in a real Ink PTY."""
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import tempfile
import termios
import time
import fcntl

root = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as folder:
    env = dict(os.environ, SIDEWORK_DATA_DIR=folder, SIDEWORK_FEED_BACKEND="disabled",
               TERM="xterm-256color", CI="false", FORCE_COLOR="0")

    def feed(*args, data=None):
        return json.loads(subprocess.check_output(
            ["python3", "-B", "s3jobs/feed.py", *args], cwd=root, env=env, input=data))

    feed("follow", "Search")
    feed("import", data=b"https://example.org/payments\tPayments news")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 110, 0, 0))
    proc = subprocess.Popen(["node", "desktop/main.mjs"], cwd=root, env=env,
                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)

    received = bytearray()

    def read(seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if select.select([master], [], [], max(0, until - time.monotonic()))[0]:
                try:
                    received.extend(os.read(master, 65536))
                except OSError:
                    return

    def wait_for(expected):
        until = time.monotonic() + 5
        while time.monotonic() < until:
            if expected.encode() in received:
                received.clear()
                return
            read(0.1)
        raise AssertionError((expected, received.decode(errors="replace")[-600:]))

    def key(value):
        os.write(master, value)
        read(0.35)

    try:
        wait_for("Daily project brief")
        key(b"\t")
        wait_for("Payments news")
        key(b"t")
        wait_for("Followed interests")
        key(b"e")
        key(b"Z")
        key(b"\r")
        wait_for("Following Search")
        active = [topic["name"] for topic in feed("list")["topics"] if topic["enabled"]]
        assert active == ["Search"], f"Editing an existing subscription created {active}"
        key(b"j")
        key(b"e")
        wait_for("Follow a topic")
        key(b"\x1b[200~ news\x1b[201~")
        key(b"\r")
        wait_for("Following Payments news")
        state = feed("list")
        assert {topic["name"] for topic in state["topics"]} == {"Search", "Payments news"}
        assert any(a["saved"] and a["url"] == "https://example.org/payments"
                   for a in state["articles"])
        key(b"q")
        assert proc.wait(timeout=3) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3)
        os.close(master)
print("PASS: suggested topic customized, saved article retained, existing follow preserved")
