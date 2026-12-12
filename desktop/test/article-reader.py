"""Offline PTY regression for the NASA reader and the citation-only path."""
import base64
from contextlib import contextmanager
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
import tempfile
import termios
import time

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = "https://science.nasa.gov/resource/apollo-8s-iconic-earthrise/"
CITATION = "https://dl.acm.org/doi/full/10.1145/3837053.3837342"


@contextmanager
def terminal(env, columns, rows):
    master, slave = pty.openpty()

    def resize(cols, lines):
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", lines, cols, 0, 0))

    resize(columns, rows)
    child = subprocess.Popen(["node", "desktop/main.mjs"], cwd=ROOT, env=env,
                             stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)

    def frame(keys=b"", duration=0.4, until=None):
        if keys:
            os.write(master, keys)
        end = time.monotonic() + duration
        output = bytearray()
        while time.monotonic() < end and select.select(
                [master], [], [], max(0, end - time.monotonic()))[0]:
            try:
                data = os.read(master, 65536)
            except OSError:
                break
            if not data:
                break
            output.extend(data)
            if until and until in output:
                break
        return bytes(output)

    try:
        assert b"Daily project brief" in frame(duration=8, until=b"Daily project brief")
        yield frame, resize, child.pid
    finally:
        try:
            os.write(master, b'q')
            frame(duration=0.25)
            child.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            child.kill()
            child.wait(timeout=2)
        finally:
            os.close(master)


def first_still(frame):
    chunks = []
    for params, body in re.findall(rb"\x1b_G([^;]*);([^\x1b]*)\x1b\\", frame):
        if body:
            chunks.append(body)
            if b"m=0" in params:
                return base64.b64decode(b"".join(chunks))


def feed(env, *args, data=None):
    result = subprocess.check_output(["python3", "-B", "s3jobs/feed.py", *args], cwd=ROOT,
                                     env=env, input=data, text=True)
    return json.loads(result)


with tempfile.TemporaryDirectory() as state:
    env = dict(os.environ, SIDEWORK_DATA_DIR=state, SIDEWORK_GRAPHICS="kitty", CI="false",
               TERM="xterm-256color", FORCE_COLOR="0")
    feed(env, "import", data=CITATION + "\tMQSim 2.0")
    with terminal(env, 96, 30) as (frame, resize, pid):
        preview = frame(b"\t", 0.7)
        for label in (b"Earthrise", b"NASA/Bill Anders", b"Summary available", b"o original"):
            assert label in preview, label
        assert first_still(preview) == (ROOT/"desktop/articles/earthrise.png").read_bytes()
        detail = frame(b"\r", 0.8)
        for label in (b"SIDEWORK SUMMARY", b"NASA TEXT", b"NASA/Bill Anders", b"o original"):
            assert label in detail, label
        assert first_still(detail) == (ROOT/"desktop/articles/earthrise.png").read_bytes()
        end = frame(b"\x1b[F")
        assert b"under the clouds" in end and ORIGINAL.encode() in end
        assert b"a=d,d=I" in detail + frame(b"\x1b[H") + frame(b"\x1b"), "Kitty cleanup"
        row = next(a for a in feed(env, "list")["articles"] if a["url"] == ORIGINAL)
        assert row["is_read"] and not row["saved"]
        frame(b"j")
        assert b"Why stars leave arcs" in frame(b"\r")
        sample_row = frame(b"\x1b")
        assert "Included sample · Readable".encode() in sample_row
        assert b"d dismiss" not in sample_row
        frame(b"j")
        citation = frame(b"\r")
        for label in (b"LINK ONLY", b"MQSim 2.0", CITATION.encode()):
            assert label in citation, label
        assert b"\x1b_Ga=t" not in citation
        frame(b"\x1b")
        frame(b"a")
        frame(b"\x1b[200~" + ORIGINAL.encode() + b"\x1b[201~")
        assert b"Saved" in frame(b"\r", 0.8)
        restored = frame(b"\r", 0.7)
        assert b"SIDEWORK SUMMARY" in restored, re.sub(rb"\x1b_G.*?\x1b\\", b"", restored)[-1200:]

    with terminal(env, 34, 18) as (frame, _, _):
        assert b"Earthrise" in frame(b"\t")
        pages = bytearray(frame(b"\r"))
        for _ in range(4):
            pages.extend(frame(b"[6~"))
        assert b"_Ga=t" in pages, "The photo should appear when its section scrolls into view"
        assert b"NASA/Bill Anders" in pages

    env["SIDEWORK_GRAPHICS"] = "text"
    with terminal(env, 42, 18) as (frame, resize, pid):
        assert b"Earthrise" in frame(b"\t")
        frame(b"\r")
        pages = bytearray(frame(b"\x1b[F") + frame(b"\x1b[H"))
        for _ in range(5):
            pages.extend(frame(b"\x1b[6~", 0.16))
        for label in (b"SIDEWORK SUMMARY", b"blue-and-white Earth", b"NASA/Bill Anders",
                      b"NASA TEXT", b"Original Caption", b"under the clouds"):
            assert label in pages, label
        assert b"\x1b_G" not in pages
        resize(70, 24)
        os.kill(pid, signal.SIGWINCH)
        assert b"NASA" in frame()
        frame(b"\x1b")
        assert b"Earthrise" in frame(b"\r")


with tempfile.TemporaryDirectory() as state:
    original = "https://example.org/paper#methods"
    log = Path(state) / "opened-url"
    hook = Path(state) / "capture-open.mjs"
    hook.write_text("""
import childProcess from 'node:child_process';
import {syncBuiltinESMExports} from 'node:module';
import {writeFileSync} from 'node:fs';
const execFile = childProcess.execFile;
childProcess.execFile = function (program, ...args) {
    if (program === '/usr/bin/open' || program === 'xdg-open') {
        writeFileSync(process.env.SIDEWORK_TEST_OPENED, args[0].at(-1));
        return execFile('/usr/bin/true', [], args.at(-1));
    }
    return execFile(program, ...args);
};
syncBuiltinESMExports();
""")
    env = dict(os.environ, SIDEWORK_DATA_DIR=state, SIDEWORK_GRAPHICS="text",
               CI="false", TERM="xterm-256color", FORCE_COLOR="0",
               NODE_OPTIONS="--import=" + hook.as_uri(), SIDEWORK_TEST_OPENED=str(log))
    with terminal(env, 95, 24) as (frame, _, _):
        frame(b"\t")
        frame(b"a")
        frame(b"\x1b[200~" + original.encode() + b"\x1b[201~")
        assert b"Saved" in frame(b"\r", 0.8)
    with terminal(env, 95, 24) as (frame, _, _):
        frame(b"\t")
        frame(b"j")
        frame(b"j")
        assert original.encode() in frame(b"\r")
        assert b"Opened original." in frame(b"o", 0.8)
        assert log.read_text() == original

print("PASS Earthrise full text, original, exact photo bytes, credit, narrow fallback, "
      "resize, selection, pasted/saved restart, owned article, MQSim link only.")
