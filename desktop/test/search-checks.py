"""Use only a temporary library and the public import/check interfaces."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

H = runpy.run_path(str(Path(__file__).with_name("search-review.py")))
ROOT = H["ROOT"]
terminal, controls = H["terminal"], H["controls"]
READER = Path("runtime/search_checks.py")
SAMPLE = [
    ("safe", "oak table", "oak", "oak", "oak"),
    ("lamp", "blue desk lamp", "lamp-blue", "lamp-blue", "lamp-red"),
    ("mug", "striped mug", "stripe", "plain", "stripe"),
    ("pen", "black gel pen", "black", "red", "green"),
]


def cli(profile, *args, ok=True):
    result = subprocess.run([sys.executable, "-IB", str(ROOT / READER), *args], cwd=ROOT,
                            env=dict(os.environ, SIDEWORK_DATA_DIR=str(profile)),
                            timeout=8, capture_output=True, text=True)
    assert result.returncode == (0 if ok else 1)
    reply = json.loads(result.stdout)
    if not ok:
        assert reply["status"] == "invalid"
    return reply


def make_run(profile, name="Catalog sample", rows=SAMPLE):
    file = profile.parent / "cases.jsonl"
    fields = ("id", "query", "expected", "before", "after")
    file.write_text("".join(json.dumps(dict(zip(fields, row))) + "\n" for row in rows))
    run = cli(profile, "import", file, "--name", name)
    file.unlink()
    return run["run_id"]


def choose(see, press):
    H["choose_review"](see, press)
    return press(b"j", "› My search checks", "Enter Review local sets", "No uploads")


def unavailable(app, parent, size):
    profile = parent / "missing"
    checks = profile / "search-checks"
    (checks / "not-a-run").mkdir(parents=True)
    with terminal(app, profile, *size) as fd:
        see, press = controls(fd, *size)
        assert "My search checks" not in H["choose_review"](see, press)
        if (app / "runtime/compare.py").exists():
            press(b"j", "› Compare implementations")
        press(b"j", "› Django")
    (checks / ("a" * 64)).mkdir()
    with terminal(app, profile, *size) as fd:
        see, press = controls(fd, *size)
        choose(see, press)
        failed = press(b"\r", "Checks unavailable", "r Retry")
        assert "PRIVATE" not in failed and "match this set" not in failed
        press(b"\x1b", "› My search checks")
        press(b"k", "› Review search changes")
    print("PASS", size, "· absent row in a fresh library, failed reader, safe adjacent return")


def saved(profile, size):
    run = make_run(profile)
    with terminal(ROOT, profile, *size) as fd:
        see, press = controls(fd, *size)
        choose(see, press)
        first = press(b"\r", "Target IDs only", "Catalog sample", "2/4 match this set", "2/4 before",
                      "1 lost", "1 gained", "1 right twice", "1 wrong twice",
                      "› 2/4 · Lost", "blue desk lamp", "lamp-blue", "lamp-red", "Enter inspect")
        H["save"](size[0], "personal", first)
        press(b"\r", "lamp", "Expected", "Before", "After", "lamp-blue", "lamp-red")
        press(b"\x1b", "› 2/4 · Lost")
        press(b"w", "› 3/4 · Gained", "p Pin win", "striped mug")
        press(b"p", "Pinned", "p Unpin")
        press(b"k", "› 2/4 · Lost", "w See pin")
        press(b"\t", "Reading list")
        press(b"\t", "› 2/4 · Lost", "w See pin")
    with terminal(ROOT, profile, *size) as fd:
        see, press = controls(fd, *size)
        choose(see, press)
        press(b"\r", "› 2/4 · Lost", "w See pin")
        press(b"w", "› 3/4 · Gained", "p Unpin", "striped mug")
        info = press(b"i", "search_checks.py", "export", "check")
        if run not in "".join(info.split()):
            info = press(b"\x1b[F", run[:12])
        assert run in "".join(info.split())
        press(b"\x1b", "› 3/4 · Gained")
    assert cli(profile, "show", run)["after_matches"] == 2
    print("PASS", size, "· actual CLI import, first loss, pin, Tab and cold return by identity")


def candidate(profile, run, actual, version=1):
    task = cli(profile, "export", run)
    assert all(set(item) == {"id", "query"} for item in task["rows"])
    path = profile.parent / "reply.json"
    contents = {"schema": "sidework.search-checks.reply.v1", "assignment_sha256": task["assignment_sha256"],
                "results": [{"id": key, "actual": value} for key, value in actual.items()]}
    path.write_text(json.dumps(contents))
    reply = cli(profile, "check", run, path, "--version", str(version))
    path.unlink()
    return reply


def versions(profile, size):
    example = ROOT / "examples/search-checks/golden.jsonl"
    run = cli(profile, "import", example, "--name", "Catalog sample")["run_id"]
    answers = [json.loads(line) for line in example.read_text().splitlines()]
    complete = {row["id"]: row["expected"] for row in answers}
    partial = dict(lamp="lamp-blue", kettle="kettle-glass", chair="chair-red", thermos="thermos-glass")
    with terminal(ROOT, profile, *size) as fd:
        see, press = controls(fd, *size)
        choose(see, press)
        press(b"\r", "› 1/5 · Lost", "3/5 before", "2/5 match this set")
        press(b"w", "› 2/5 · Gained", "steel kettle")
        press(b"p", "Pinned #2")
        press(b"k", "› 1/5 · Lost")
        first = candidate(profile, run, partial)
        assert first["matched"] == 1 and first["coverage"] == "incomplete"
        press(b"r", "c Candidate 1", "2/5 match this set", "› 1/5 · Lost")
        grade = press(b"c", "V1 · 1/5 match this set", "Incomplete · 4 of 5", "Losses fixed 1",
                      "Wins lost 1", "New losses 1", "Missing 1", "› 1/5 · Fixed loss",
                      "lamp-blue", "lamp-red", "Pinned #2 · Lost win")
        H["save"](size[0], "fixed", grade)
        press(b"j", "› 2/5 · Lost win", "kettle-steel", "kettle-glass")
        press(b"j", "› 3/5 · New regression", "chair-red")
        press(b"j", "› 4/5 · Missing", "— Missing")
        press(b"j", "› 5/5 · Wrong", "thermos-glass")
        press(b"w", "› 2/5 · Lost win")
        press(b"\r", "Expected · kettle-steel", "Actual · kettle-glass")
        second = candidate(profile, run, complete, version=2)
        assert second["matched"] == 5 and second["coverage"] == "complete"
        press(b"\x1b", "V1 · 1/5", "Lost win", "V2 available", "c Candidate 2")
    with terminal(ROOT, profile, *size) as fd:
        see, press = controls(fd, *size)
        choose(see, press)
        press(b"\r", "V1 · 1/5", "V2 available", "› 2/5 · Lost win", "Pinned #2")
        full = press(b"c", "V2 · 5/5 match this set", "5 returned", "Pinned #2", "Still right")
        assert "ship" not in full.lower() and "Incomplete" not in full
        H["save"](size[0], "complete", full)
        press(b"c", "2/5 match this set", "› 2/5 · Gained", "p Unpin")
    print("PASS", size, "· five-case fixture, fixed, lost, new, missing, wrong and explicit candidate choice")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        app = Path(folder) / "incomplete"
        H["stage"](app)
        (app / "runtime/search_review.py").touch()
        (app / READER).write_text("raise SystemExit('PRIVATE ERROR')\n")
        for size in H["SIZES"]:
            parent = Path(folder) / str(size[0])
            parent.mkdir()
            unavailable(app, parent, size)
            if (ROOT / READER).is_file():
                saved(parent / "profile", size)
                versions(parent / "versions", size)
        if not (ROOT / READER).is_file():
            print("SKIP imported sets · separate local reader not installed")
