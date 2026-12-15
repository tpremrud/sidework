"""Check the visible Projects detail after Enter in a 34 × 18 terminal."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time

ROOT = Path(__file__).resolve().parents[2]
TRACE = ROOT / "s3jobs/evidence/combined-rex-2026-12-07.json"
CSI = re.compile(rb"\x1b\[[?\d;:]*[a-zA-Z~]")


def stage_app(app):
    # S3 can be checked out without S2. Only the runtime CLI is a recorded stand-in.
    desktop = app / "desktop"
    desktop.mkdir()
    for module in (ROOT / "desktop").glob("*.mjs"):
        shutil.copyfile(module, desktop / module.name)
    for path in ("desktop/node_modules", "desktop/articles", "s3jobs", "spikes", "apps"):
        (app / path).symlink_to(ROOT / path, target_is_directory=True)
    (app / "runtime").mkdir()
    (app / "runtime/sidework.py").symlink_to(ROOT / "desktop/test/fixtures/snake-runtime.py")


def read_frame(master, width, height, ready):
    # Ink repaints complete text frames, each bounded by the SideWork header and footer.
    # Evaluate only the latest full viewport so an old or scrolled-off line cannot pass.
    received = bytearray()
    deadline = time.monotonic() + 8
    frame = ""
    while time.monotonic() < deadline:
        if not select.select([master], [], [], 0.1)[0]:
            continue
        received.extend(os.read(master, 65536))
        clean = CSI.sub(b"", received).decode(errors="replace").replace("\r", "")
        header = max(clean.rfind(f"  SideWork{gap}Projects{badge}{gap}Explore")
                     for gap in (" ", "  ") for badge in ("", "•"))
        if header < 0:
            continue
        frame = clean[header:].rstrip("\n")
        rows = frame.split("\n")
        # Ink may leave the final help row empty. Only accept that case after the full rule.
        if len(rows) == height - 1 and rows[-1].strip() == '─' * (width - 4):
            rows.append('')
        # Adjacent widths fit the same character bound. Wait for the new header rule after a resize.
        if len(rows) != height or rows[1].strip() != '─' * (width - 4):
            continue
        if all(len(row.replace("\u200d", "")) <= width for row in rows) and ready(frame):
            return frame
    raise AssertionError(f"Timed out waiting for the {width} × {height} viewport:\n{frame}")


def controls(fd, width, height):
    """Read whole Ink frames after a real key or a group of keys in one terminal write."""
    def see(*words):
        return read_frame(fd, width, height, lambda frame: all(word in frame for word in words))

    def press(keys, *words):
        os.write(fd, keys)
        return see(*words)

    return see, press


@contextmanager
def terminal(app, library, width, height, *, with_resize=False):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
    env = dict(os.environ, SIDEWORK_DATA_DIR=str(library), SIDEWORK_PYTHON=sys.executable,
               SIDEWORK_GRAPHICS="text", CI="false", FORCE_COLOR="0", TERM="xterm-256color")
    child = subprocess.Popen(["node", "desktop/main.mjs"], cwd=app, stdin=slave, stdout=slave,
                             stderr=slave, env=env, start_new_session=True)
    os.close(slave)
    def resize(columns, rows):
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        child.send_signal(signal.SIGWINCH)

    try:
        yield (master, resize) if with_resize else master
        os.write(master, b"q")
        # Ink flushes the final frame on exit. Keep draining the PTY so it can finish.
        deadline = time.monotonic() + 3
        while child.poll() is None and time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    os.read(master, 65536)
                except OSError:
                    break
        assert child.wait(timeout=3) == 0
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        os.close(master)


def walkthrough(app, receipt, width, height):
    library = app / f"library-{width}"
    with terminal(app, library, width, height) as master:
        outcome = receipt["result"].strip()
        overview = read_frame(master, width, height, lambda frame:
                              "› " + receipt["task"] in frame and outcome in " ".join(frame.split()))
        assert receipt["id"] not in "".join(overview.split()), overview
        print(f"{width} × {height} before Enter\n{overview}\n")
        os.write(master, b"\r")
        detail = read_frame(master, width, height, lambda frame:
                            any(line.strip() == receipt["task"] + " · ready" for line in frame.splitlines())
                            and "Opening saved run" not in frame)
        # Hard-wrapped digests have no spaces. The title and outcome wrap at word boundaries.
        words = " ".join(detail.split())
        compact = "".join(detail.split())
        title = receipt["task"]
        assert title in words and outcome in words, f"Outcome missing from first viewport:\n{detail}"
        assert receipt["id"] not in compact and receipt["snapshot"] not in compact, detail
        assert words.index(title) < words.index(outcome), detail
        assert "Files checked" in detail and "snake.py" in detail
        assert "l run history" in detail
        print(f"{width} × {height}\n{detail}\n")
        if width == 95:
            os.write(master, b"l")
            history = read_frame(master, width, height, lambda f: "Run history" in f and "Attempt 2" in f)
            assert all(label in history for label in ("Attempt 1", "Failed", "Attempt 2", "Completed"))
            assert "Snapshot " + receipt["snapshot"] in history
            os.write(master, b"\x1b")
            read_frame(master, width, height, lambda f: "Files checked" in f and outcome in " ".join(f.split()))
            library = app / f"library-{width}"
            (library / "publish-next").touch()
            # The fixture records each completed metadata poll and each full report read.
            calls = library / "runtime-calls"
            before = calls.read_text().splitlines().count("runs")
            deadline = time.monotonic() + 9
            frames = bytearray()
            while calls.read_text().splitlines().count("runs") < before + 2:
                assert time.monotonic() < deadline, "Expected two live metadata polls"
                if select.select([master], [], [], 0.1)[0]:
                    frames.extend(os.read(master, 65536))
            assert "show next-snake-run" not in calls.read_text(), calls.read_text()
            assert b"New check outcome" not in frames
            os.write(master, b"\x1b")
            read_frame(master, width, height, lambda frame: "New check outcome" in frame)
            os.write(master, b"\r")
            later = read_frame(master, width, height, lambda frame: "Files checked" in frame and "New check outcome" in frame)
            assert "New check outcome" in later

def retry_walkthrough(app):
    width, height = 95, 18
    library = app / "retry-library"
    library.mkdir()
    stage = library / "retry-stage"
    stage.write_text("failed")
    with terminal(app, library, width, height) as master:
        read_frame(master, width, height, lambda f: "Confirm the right wall · failed" in f)
        deadline = time.monotonic() + 3
        while not list((library / "brief-seen").glob("*")):
            assert time.monotonic() < deadline, "Expected failure acknowledgement"
            time.sleep(0.05)
        stage.write_text("queued")
        read_frame(master, width, height, lambda f: "Confirm the right wall · queued" in f)
        stage.write_text("ready")
        print(read_frame(master, width, height, lambda f: "Confirm the right wall · recovered" in f))
        while len(list((library / "brief-seen").glob("*"))) < 2:
            assert time.monotonic() < deadline + 9, "Expected retry acknowledgement"
            time.sleep(0.05)
    with terminal(app, library, width, height) as master:
        reopened = read_frame(master, width, height, lambda f: "Confirm the right wall · latest ready" in f)
        assert "recovered" not in reopened
        print(reopened)


def sync_walkthrough(app, receipt):
    width, height = 95, 18
    library = app / "sync-library"
    library.mkdir()
    (library / "sync-only").touch()
    with terminal(app, library, width, height) as master:
        read_frame(master, width, height, lambda f: "› Project sync · ready" in f)
        os.write(master, b"\r")
        detail = read_frame(master, width, height, lambda f: "Project snapshot saved." in f)
        assert receipt["snapshot"] not in detail
        os.write(master, b"l")
        history = read_frame(master, width, height, lambda f: "Run history" in f)
        assert "Snapshot " + receipt["snapshot"] in history
        assert "No attempt events recorded." in history
        assert "Awaiting a completed result." not in detail
        print(detail)


if __name__ == "__main__":
    run = json.loads(TRACE.read_text())["previously_recorded_live_snake"]
    with tempfile.TemporaryDirectory() as temporary:
        app = Path(temporary)
        stage_app(app)
        for size in ((34, 18), (95, 18)):
            walkthrough(app, run, *size)
        retry_walkthrough(app)
        sync_walkthrough(app, run)
