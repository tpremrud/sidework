"""Drive fixed SideWork revisions in disposable terminals. Only named events reach the keyboard."""
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import tarfile
import tempfile
import termios
import time

from fixture import CANARY, IDS, record
from proposals import LIMIT, expected

HERE = Path(__file__).resolve().parent
VERSIONS = {
    "0c18cdd": "0c18cddba70f526887a98198a94d86f149a18e98",
    "bb4d7e1": "bb4d7e123983071f8a6237915fa1d76eb23d7d3d",
    "354d48e": "354d48e0e44dcc21c605b81a075b117cb636c8ff",
}
ARCHIVES = {
    **VERSIONS,
    "7784915": "7784915bcaeb3a1d7c2929882e532028ec2ec378",
    "bdad918": "bdad91898d1b77f15e10128ce797bcd9cdb62f2e",
}
SIZES = {34: 18, 95: 28}
KEYS = {"down": b"j", "up": b"k", "new": b"n", "enter": b"\r", "back": b"\x1b", "tab": b"\t"}
MODES = {"fail", "timeout", "heal", "slow"}
CSI = re.compile(rb"\x1b\[[?\d;:]*[a-zA-Z~]")
HEADER = re.compile(r"  SideWork +Projects•? +Explore")


def stage(folder, revision):
    archive = subprocess.check_output([
        "git", "--no-replace-objects", "archive", ARCHIVES[revision],
        "desktop", "apps/registry.mjs", "spikes/project-example/observations.json",
        "spikes/archil/live-composition.json",
    ])
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        for member in files:
            if member.isfile() and ".." not in Path(member.name).parts and not member.name.startswith("/"):
                dest = folder / member.name
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(files.extractfile(member).read())
    modules = Path(os.environ.get("STUDY_MODULES", "desktop/node_modules")).resolve(strict=True)
    (folder / "desktop/node_modules").symlink_to(modules)
    (folder / "runtime").mkdir()
    (folder / "runtime/sidework.py").touch()
    home = folder / "home"
    for name in ("saved", "data"):
        (home / name).mkdir(parents=True)
    for name in IDS:
        (home / "saved" / name).write_text(json.dumps(record(name), sort_keys=True))
    (home / "audit").touch()
    (home / "mode").write_text("heal")
    double = home / "read"
    double.write_bytes(f"#!{sys.executable} -I\n".encode() + (HERE / "fixture.py").read_bytes())
    double.chmod(0o700)
    return home


def fingerprints(home):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((home / "saved").iterdir())}


def readers_released(home):
    file = home / "delayed"
    if not file.exists():
        return True
    for pid in file.read_text().splitlines():
        try:
            os.kill(int(pid), 0)
            return False
        except ProcessLookupError:
            pass
    return True


def observation(frame):
    rows = [row.strip() for row in frame.splitlines()]
    marked = next((row for row in rows if row.startswith("› ")), "")
    label = next((word for key, word in [("Enter Choose YAML", "yaml"), ("Enter View result", "result")]
                  if key in frame), "none")
    focus = "yaml" if marked == "› Choose YAML" else "none"
    opened = "yaml" if "Paste the path" in frame else "none"
    for name, identity in IDS.items():
        if marked.startswith("› " + identity[:6] + " "):
            focus = name
        if "Inspect pair" in frame and identity[:6] in frame:
            opened = name
    visible = sorted((frame.index(identity[:6]), name) for name, identity in IDS.items()
                     if "Saved runs" in frame and identity[:6] in frame)
    return {"rows": [name for _, name in visible], "focus": focus, "marked": marked, "label": label, "opened": opened,
            "warning": "Could not read saved runs." in frame, "frame": frame}


def at_edge(frame, key):
    if key not in (KEYS["up"], KEYS["down"]):
        return False
    previous = observation(frame)
    choices = ["yaml", *previous["rows"]]
    return previous["focus"] == choices[0 if key == KEYS["up"] else -1]


class Pane:
    def __init__(self, folder, home, width):
        self.width = width
        self.height = SIZES[width]
        self.home = home
        self.raw = bytearray()
        self.frame = ""
        self.fd, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", self.height, width, 0, 0))
        env = {"HOME": str(home), "PATH": str(home), "SIDEWORK_PYTHON": str(home / "read"),
               "SIDEWORK_DATA_DIR": str(home / "data"), "SIDEWORK_GRAPHICS": "text",
               "CI": "false", "FORCE_COLOR": "0", "TERM": "xterm-256color", "TZ": "UTC",
               "LANG": "en_US.UTF-8"}
        try:
            self.child = subprocess.Popen([shutil.which("node"), "--require", HERE / "guard.cjs",
                                           "desktop/main.mjs"], env=env, cwd=folder,
                                          stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        finally:
            os.close(slave)

    def read(self, delay):
        if select.select([self.fd], [], [], delay)[0]:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                data = b""
            self.raw.extend(data)
            return bool(data)
        return False

    def screen(self, key, ready, timeout=6):
        start = len(self.raw)
        deadline = time.monotonic() + timeout
        if key:
            os.write(self.fd, key)
        last = ""
        while time.monotonic() < deadline:
            if not self.read(0.05):
                if self.child.poll() is not None:
                    break
                continue
            text = CSI.sub(b"", self.raw[start:]).decode(errors="replace").replace("\r", "")
            heads = list(HEADER.finditer(text))
            if not heads:
                last = text
                continue
            last = text[heads[-1].start():].rstrip("\n")
            rows = last.splitlines()
            if len(rows) == self.height - 1 and rows[-1].strip() == "─" * (self.width - 4):
                rows.append("")
            if (len(rows) == self.height and rows[1].strip() == "─" * (self.width - 4)
                    and rows[-2].strip() == rows[1].strip() and ready(last)):
                return last
        # Ink can flush only cursor control bytes when a key cannot move the highlight.
        if not last.strip() and self.child.poll() is None and at_edge(self.frame, key):
            return self.frame
        raise RuntimeError(f"Incomplete viewport after {key!r}: {last[-1600:]}")

    def start(self):
        self.screen(None, lambda s: "› Snake" in s)
        for label in ["Treasury", "Django", "Connect to Archil", "Run experiment"]:
            self.screen(b"j", lambda s: "› " + label in s)
        self.frame = self.screen(b"\r", lambda s: "Saved runs" in s and "aaaaaa" in s)
        return self.frame

    def calls(self):
        return (self.home / "audit").read_text().splitlines()

    def step(self, event):
        before = len(self.calls())
        start = time.monotonic()
        if event in MODES:
            (self.home / "mode").write_text(event)
        elif event == "arrive":
            (self.home / "arrival").touch()
        else:
            limit = 0.75 if at_edge(self.frame, KEYS[event]) else 6
            self.frame = self.screen(KEYS[event], settled, limit)
        return {**observation(self.frame), "event": event, "reads": self.calls()[before:],
                "ms": round((time.monotonic() - start) * 1000)}

    def finish(self):
        os.write(self.fd, b"q")
        deadline = time.monotonic() + 2
        while self.child.poll() is None and time.monotonic() < deadline:
            self.read(0.03)
        return self.child.poll()

    def close(self):
        if self.child.poll() is None:
            os.killpg(self.child.pid, signal.SIGKILL)
            self.child.wait()
        os.close(self.fd)


def settled(frame):
    if "Checking saved evidence" in frame or "Opening saved runs" in frame:
        return False
    return any(token in frame for token in
               ["Enter Choose YAML", "Enter View result", "Paste the path", "Inspect pair", "Earthrise"])


def replay(revision, width, events):
    if not 1 <= len(events) <= LIMIT:
        raise ValueError("Invalid event count")
    expected(events)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp).resolve()
        home = stage(folder, revision)
        original = fingerprints(home)
        start = time.monotonic()
        pane = Pane(folder, home, width)
        try:
            initial = pane.start()
            steps = [pane.step(event) for event in events]
            before_cleanup = len(pane.calls())
            if steps and steps[-1]["opened"] == "yaml":
                pane.step("back")
            code = pane.finish()
            calls = pane.calls()
            writes = [p for p in (home / "data").rglob("*") if p.is_file()]
            leak = CANARY.encode() in pane.raw or any(CANARY.encode() in p.read_bytes() for p in writes)
            return {"revision": VERSIONS[revision], "size": [width, SIZES[width]],
                    "initial": initial, "steps": steps, "exit": code, "calls": calls,
                    "ms": round((time.monotonic() - start) * 1000),
                    "intact": original == fingerprints(home), "saved": original,
                    "leak": leak, "blocked": [c for c in calls if c == "blocked"],
                    "released": readers_released(home), "cleanup_reads": calls[before_cleanup:],
                    "writes": len(writes)}
        finally:
            pane.close()
