"""Exercise the operator's local comparison path with a clean, offline library."""
import hashlib
import shutil
import time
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
        press(b"t", "Prepare repair", "probe1", "root", "Enter save")
        press(b"\r", "Repair saved", "v Check revision")
        [repair] = (profile / "comparisons/repairs").glob("*.json")
        assert hashlib.sha256(repair.read_bytes()).hexdigest() == repair.stem
        pair = json.loads(repair.read_bytes())
        assert pair["loss"]["id"] == "probe1" and pair["pin"]["id"] == "root"
        press(b"v", "Revised .py")
        revised = folder / "my change.py"
        shutil.copyfile(ROOT / "examples/compare/ci/revised.py", revised)
        press(b"\x1b[200~"+os.fsencode(revised)+b"\x1b[201~", "change.py")
        press(b"\r", "Check revision", "swapped.py", "Enter run")
        frame = press(b"\r", "Parent +", "Pair passed", "probe1", "Pin · root")
        assert "9/9" in frame, frame
        press(b"\r", "Parent · Skip", "Actual · Include", "Baseline")
        press(b"\x1b", "Pair passed")
        press(b"i", "Pair · root", "Pair · probe1")


def own(folder, size):
    project = folder / "q h project"
    shutil.copytree(ROOT / "examples/compare/search", project)
    profile = folder / "own"
    file = project / "comparison.json"
    source = project / "a.py"
    path = b"\x1b[200~" + os.fsencode(file) + b"\x1b[201~"
    # The only chat available is a recording stub. Never fall through to a system executable.
    for name in ("rex", "codex"):
        stub = folder / name
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" >> "$HOME/opened"\n')
        stub.chmod(0o700)
    links = profile / "session-links"
    links.mkdir(parents=True)
    binding = links / (hashlib.sha256(os.fsencode(project)).hexdigest()+".json")
    session = "11111111-2222-3333-4444-555555555555"
    def bind(key):
        binding.write_text(json.dumps(dict(project=str(project), cwd=str(project), link="codex "+key)))
    bind(session)
    opened = folder / "opened"
    from unittest.mock import patch
    with patch.dict(os.environ, HOME=str(folder), REX_BLOCK="fake", PATH=str(folder)+":"+os.environ["PATH"]):
        with H["terminal"](ROOT, profile, *size) as fd:
            see, press = choose(fd, size)
            press(b"1", "8 cases", "Enter run")
            press(b"a", "Archil needs")
            press(b"\x1b", "Search relevance")
            press(b"f", "Open comparison.json")
            press(path, "comparison.json", "q h")
            press(b"\r", "Enter run", "8 cases")
            original = source.read_bytes()
            source.write_bytes(original+b"\n")
            press(b"\r", "Plan changed")
            source.write_bytes(original)
            assert not (profile / "comparisons/index.sqlite3").exists()
            press(b"\x1b", "Search relevance")
            press(b"f", "Open comparison.json")
            press(path, "q h")
            press(b"\r", "Enter run")
            os.write(fd,b"\r\r")
            time.sleep(.25)
            if size[0] == 34:
                press(b"\x1b[F", "Plan SHA-256")
            assert not (profile / "comparisons/index.sqlite3").exists()
            press(b"\r", "Gain · q001", "Keep brand")
            press(b"c", "Type then color")
            press(b"c", "Keep brand")
            press(b"j", "Kept · q002")
            press(b"p", "Pin · q002")
            press(b"n", "Lost · q006", "t Prepare repair")
            press(b"t", "Prepare repair")
            press(b"\r", "g Review linked chat")
            press(b"g", "Open linked chat", "11111111")
            bind(session.replace("1111","8888"))
            press(b"\r", "Chat link changed")
            assert not opened.exists()
            bind(session)
            press(b"\x1b", "Enter verify run")
            press(b"\r", "Lost · q006", "Pin · q002")
            press(b"t", "g Review linked chat")
            press(b"g", "Open linked chat")
            press(b"\r", "Chat opened")
            assert opened.read_text().splitlines() == [
                "split", "-b", "fake", "-c", str(project), "--shell=none", "--label",
                "codex chat", "--", str(folder / "codex"), "resume", session]
            [repair] = (profile / "comparisons/repairs").glob("*.json")
            raw = repair.read_bytes()
            repair.write_bytes(raw[:-1]+b"x")
            see("Comparison unavailable")
            repair.write_bytes(raw)
            press(b"\x1b", "Enter verify run")
            press(b"\r", "Lost · q006")
            receipt = profile / "comparisons/objects" / json.loads(raw)["receipt"]
            body = receipt.read_bytes()
            receipt.write_bytes(body[:-1]+b"x")
            frame = see("Comparison unavailable")
            assert "q006" not in frame and "Keep brand" not in frame
            receipt.write_bytes(body)
            press(b"r", "Enter verify run")
            press(b"\r", "Lost · q006", "Pin · q002")


if __name__ == "__main__":
    for size in H["SIZES"]:
        with TemporaryDirectory() as tmp:
            own(Path(tmp).resolve(), size)
            compare(Path(tmp).resolve(), size)
        print("PASS", size)
