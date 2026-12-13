"""Exercise the operator's local comparison path with a clean, offline library."""
import json
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

H = runpy.run_path(str(Path(__file__).with_name("search-review.py")))
ROOT = H["ROOT"]


def choose(fd, size):
    see, press = H["controls"](fd, *size)
    H["choose_review"](see, press)
    press(b"j", "› Compare implementations")
    press(b"\r", "Search relevance", "CI file selection")
    return see, press


def compare(folder, size):
    profile = folder / "library"
    with H["terminal"](ROOT, profile, *size) as fd:
        see, press = choose(fd, size)
        press(b"2", "CI file selection", "Local", "9 cases", "0 calls", "Enter run")
        assert not (profile / "comparisons/index.sqlite3").exists()
        press(b"\r", "Skip leak probes", "root", "standard")
        press(b"p", "Pin · root")
        press(b"n", "Lost · probe1", "Pin · root")
        press(b"\r", "Expected · Include", "Actual · Skip", "t Prepare repair")
        press(b"\t", "Reading list")
        press(b"\t", "probe1", "t Prepare repair")
        press(b"\x1b", "Lost · probe1")
        press(b"r", "no-leaks", "0 candidate", "Enter grade")
        press(b"\r", "no-leaks", "probe1", "Pin · root")
        press(b"r", "standard", "Lost · probe1")
    with H["terminal"](ROOT, profile, *size) as fd:
        _, press = choose(fd, size)
        press(b"\r", "Lost · probe1", "Pin · root")


if __name__ == "__main__":
    for size in H["SIZES"]:
        with TemporaryDirectory() as tmp:
            compare(Path(tmp).resolve(), size)
        print("PASS", size)
