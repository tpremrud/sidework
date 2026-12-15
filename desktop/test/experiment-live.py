"""Exercise the paid confirmation boundary with a real planner and an intercepted submit."""
import fcntl
import json
import os
from pathlib import Path
import runpy
import signal
import struct
import subprocess
import termios
import shutil
import sys
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
H = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))

# The shim injects availability for a local preview. It never calls confirm or a provider.
SHIM = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
args = sys.argv[1:]
if args[2:4] == ["experiment", "preview"]:
    with (Path.home() / "previews").open("a") as stream:
        print(json.dumps(args[4:]), file=stream)
    result = json.loads(subprocess.check_output([sys.executable, *args]))
    assert not result["availability"]["ready"]
    if (Path.home() / "staged").exists():
        result["availability"] = {"ready": True, "approval": "intercepted", "checkpoint": True}
    print(json.dumps(result))
elif args[2:4] == ["experiment", "confirm"]:
    if (Path.home() / "changed").exists():
        print(json.dumps({"error": "Reservation changed. Review again."}), file=sys.stderr)
        sys.exit(1)
    with (Path.home() / "submissions").open("a") as stream:
        print(json.dumps(args[4:]), file=stream)
    print(json.dumps({"error": "Intercepted in test"}), file=sys.stderr)
    sys.exit(1)
else:
    os.execv(sys.executable, [sys.executable, *args])
'''


def walk(home, width, height):
    src = home / "statements with spaces"
    shutil.copytree(ROOT / "examples/experiments", src)
    plan = src / "refunds-archil.yaml"
    other = plan.with_name(plan.name + ".yaml")
    other.write_text(plan.read_text().replace("Can an analyst note improve a refund check?", "Changed YAML"))
    previews = home / "previews"
    shim = home / "intercept"
    shim.write_text(SHIM)
    shim.chmod(0o700)
    submitted = home / "submissions"

    def send(data, *words):
        if data:
            os.write(fd, data)
        frame = H["read_frame"](fd, width, height, lambda f: all(w in " ".join(f.split()) for w in words))
        if "EXPERIMENT_FRAMES" in os.environ:
            folder = Path(os.environ["EXPERIMENT_FRAMES"])
            (folder / (str(width) + "-live-" + words[0].split()[0] + ".txt")).write_text(frame)
        return frame

    def unused():
        time.sleep(0.18)
        assert not submitted.exists(), "An unconfirmed live action was sent"

    def paste():
        send(b"\x1b[200~" + str(plan).encode() + b"\x1b[201~", ".yaml")

    popen = subprocess.Popen
    children = []

    def watch(*args, **kwargs):
        children.append(popen(*args, **kwargs))
        return children[-1]

    def resize(rows):
        nonlocal height
        height = rows
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
        children[0].send_signal(signal.SIGWINCH)

    with patch("subprocess.Popen", side_effect=watch), \
            patch.dict(os.environ, {"HOME": str(home), "PATH": os.environ["PATH"]}, clear=True), \
            patch.object(sys, "executable", str(shim)), H["terminal"](ROOT, home / "data", width, height) as fd:
        send(None, "› Snake")
        for _ in range(3):
            send(b"j", "› ")
        send(b"j", "› Run experiment")
        send(b"\r", "Choose YAML")
        send(b"\r", "Paste")
        paste()
        # Same read, stale path. Both plan.yaml and plan.yaml.yaml are usable.
        for edit, visible in [(b"x", ".yamlx▏"), (b"\x7f", ".yaml▏"),
                              (b"\x7f", ".yam▏"), (b"l", ".yaml▏"), (b"\x15", "▏")]:
            send(edit + b"\x1b[13u", "Paste", visible)
            unused()
            assert not previews.exists(), "Previewed stale text on a filename edit"
        send(b"\x1b[200~" + str(plan).encode() + b"\x1b[201~\x1b[13u", ".yaml▏")
        unused()
        assert not previews.exists()
        send(b".yaml\x1b[13u", ".yaml.yaml▏")
        unused()
        assert not previews.exists()
        send(b"\r", "Needs reservation", "Changed YAML")
        assert [json.loads(line)[0] for line in previews.read_text().splitlines()] == [str(other)]
        send(b"\x1b", "Choose YAML")
        paste()
        send(b"\r", "Needs reservation", "$1.20", "2 jobs")
        os.write(fd, b"\x1b[13u\x1b[121u")
        unused()
        send(b"\x1b", "Choose YAML")
        (home / "staged").touch()
        paste()
        send(b"\r", "Enter Review live", "$1.20", "2 model calls")
        send(b"\x1b[13u\x1b[121u", "Run live on Archil", "y Run live", "2024-06-12")
        unused()
        full_height = height
        resize(9)
        send(None, "Enter Review live")
        frame = send(b"\x1b[13u\x1b[121u", "Enlarge", "Esc Back")
        assert "y Run live" not in frame
        os.write(fd, b"y")
        unused()
        resize(full_height)
        send(None, "Enter Review live")
        os.write(fd, b"y")
        unused()
        send(b"\r", "Run live on Archil", "y Run live", "2024-06-12")
        os.write(fd, b"\x1b[200~y\x1b[201~\x1b[13u")
        unused()
        os.write(fd, b"\r\r")
        unused()
        send(b"\t\x1b[121u", "Reading list")
        send(b"\t", "Enter Review live")
        unused()
        send(b"\r", "Run live on Archil")
        send(b"\x1b[27u\x1b[121u", "Enter Review live")
        unused()
        send(b"\r", "Run live on Archil")
        changed = home / "changed"
        changed.touch()
        send(b"y", "Inputs changed", "r Refresh preview")
        changed.unlink()
        send(b"r\x1b[13u\x1b[121u", "Enter Review live")
        unused()
        send(b"\r", "Run live on Archil")
        send(b"\x1b[121u\x1b[121u", "Intercepted in test", "Choose YAML")
        time.sleep(0.2)
        calls = [json.loads(line) for line in submitted.read_text().splitlines()]
        assert len(calls) == 1 and calls[0][0] == str(plan) and calls[0][-2:] == ["--approve-live", "intercepted"]
        assert not (src / "results").exists()
        print(f"PASS {width}×{height}, one explicit request intercepted, zero dispatches")


for dimensions in ((34, 18), (95, 28)):
    with TemporaryDirectory() as temp:
        walk(Path(temp).resolve(), *dimensions)
