"""A second desktop, interrupted writes and changed verifier outputs must not corrupt a saved decision."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import os
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory

helpers = runpy.run_path(str(Path(__file__).with_name("search-review.py")))
ROOT = helpers["ROOT"]
controls, terminal = helpers["controls"], helpers["terminal"]


@contextmanager
def open_review(app, library, size):
    with terminal(app, library, *size) as fd:
        see, press = controls(fd, *size)
        helpers["choose_review"](see, press)
        yield see, press


def stale_focus(app, library, size):
    with open_review(app, library, size) as (see, press):
        press(b"\r", "107 losses")
        press(b"j", "› Win")
        press(b"p", "Pinned")
        press(b"\r", "Jade 20")
        if size[0] == 34:
            press(b"\x1b[F", "purchase")
        press(b"\t", "Reading list")
        with open_review(app, library, size) as (_, other):
            other(b"\r", "› Win", "Pinned")
            other(b"k", "› Loss", "Pinned")
        restored = press(b"\t", "› Loss", "Pinned", "107 losses", "Enter inspect")
        assert "Deconovo" not in restored, restored
        press(b"\r", "Curtains")
        with open_review(app, library, size) as (_, other):
            other(b"\r", "› Loss")
            other(b"j", "› Win")
        see("Saved review unavailable")
        press(b"\r", "› Win", "107 losses", "Pinned")
        press(b"\r", "Jade 20")
        press(b"\t", "Reading list")
        press(b"\t", "Jade 20", "Pinned")
    print("PASS", size, "· stale selection resets detail on return and retry, unchanged selection keeps detail")


def interrupted(app, library, size):
    state = library / "search-review/review.json"
    with open_review(app, library, size) as (_, press):
        press(b"\r", "107 losses")
        press(b"p", "Pinned")
    pending = state.with_name("review.next")
    saved = state.read_bytes()
    pending.write_bytes(saved[:17])
    # Exit the real local writer after fsync but before the replacement. No finally block can run.
    writer = str(app / "desktop/search-review-save.py")
    crash = """
import os, runpy, sys
def stop(*args, **kwargs):
    os._exit(9)
os.replace = stop
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    expected = sha256(saved).hexdigest()
    child = subprocess.run([sys.executable, "-IB", "-c", crash, writer, str(state.parent), expected], input=b"partial")
    assert child.returncode == 9 and state.read_bytes() == saved
    with open_review(app, library, size) as (_, press):
        press(b"\r", "107 losses", "Pinned")
        press(b"j", "› Win", "Pinned")
        press(b"r", "80 losses", "Pinned")
    with open_review(app, library, size) as (_, press):
        press(b"\r", "80 losses", "› Win", "Pinned")
    newer = state.read_bytes()
    stale = subprocess.run([sys.executable, "-IB", writer, str(state.parent), expected], input=saved)
    assert stale.returncode == 1 and state.read_bytes() == newer
    print("PASS", size, "· interrupted write never replaces the last valid decision or blocks recovery")


def empty_writer(app, library, size):
    state = library / "search-review/review.json"
    writer = app / "desktop/search-review-save.py"
    body = writer.read_bytes()
    with terminal(app, library, *size) as fd:
        see, press = controls(fd, *size)
        helpers["choose_review"](see, press)
        press(b"\r", "107 losses")
        press(b"j", "› Win")
        saved = state.read_bytes()
        try:
            writer.write_bytes(b"")
            os.write(fd, b"p")
            observed = helpers["first"]["HELPERS"]["read_frame"](
                fd, *size, lambda frame: "Pinned" in frame or "unavailable" in frame)
            assert "Pinned" not in observed and state.read_bytes() == saved, observed
        finally:
            writer.write_bytes(body)
        press(b"\r", "› Win", "p Pin win")
        press(b"p", "Pinned")
    print("PASS", size, "· no success frame when a writer exits cleanly without saving")


def drift(app, library, size):
    state = library / "search-review/review.json"
    with open_review(app, library, size) as (_, press):
        press(b"\r", "107 losses")
        press(b"p", "Pinned")
        press(b"r", "75 gains")
        press(b"r", "114 gains")
    saved = state.read_bytes()
    scorer = app / "runtime/search_review.py"
    original = scorer.with_suffix(".original")
    scorer.rename(original)
    # Simulate a verifier change without a version bump. Recompute its output hash as a real verifier would.
    scorer.write_text("""
import hashlib, json, subprocess, sys
from pathlib import Path
result = json.loads(subprocess.check_output([sys.executable, "-IB", str(Path(__file__).with_suffix(".original")), *sys.argv[1:]]))
def canonical(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\\n").encode()
if result["rule"] == "irrelevant":
    del result["output_sha256"]
    result["reverse_gains"] = 114
    result["pin"]["in_filter"] = True
    result["output_sha256"] = hashlib.sha256(canonical(result)).hexdigest()
sys.stdout.buffer.write(canonical(result))
""")
    try:
        for profile in (library, library.with_name("fresh")):
            with open_review(app, profile, size) as (_, press):
                press(b"\r", "107 losses")
                failed = press(b"r", "unavailable")
                assert "114 gains" not in failed, failed
                assert state.read_bytes() == saved
    finally:
        original.replace(scorer)
    with open_review(app, library, size) as (_, press):
        press(b"\r", "107 losses", "Pinned")
        press(b"r", "75 gains", "Outside filter")
    print("PASS", size, "· mismatched regrade cannot replace a grade or pass on first use")


if __name__ == "__main__":
    if not (ROOT / "runtime/search_review.py").exists():
        print("SKIP search recovery · offline verifier is absent")
    else:
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            helpers["stage"](app)
            helpers["install_evidence"](app)
            for size in helpers["SIZES"]:
                for check in (empty_writer, drift, stale_focus, interrupted):
                    check(app, app / f"{check.__name__}-{size[0]}", size)
