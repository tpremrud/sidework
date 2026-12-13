"""Save two disclosed test examples only after a fresh, verified keyboard decision."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time
from tempfile import TemporaryDirectory

helpers = runpy.run_path(str(Path(__file__).with_name("search-checks-errors.py")))
H, ROOT, checks = (helpers[key] for key in ("H", "ROOT", "checks"))
open_sets, make_run, candidate = (helpers[key] for key in ("open_sets", "make_run", "candidate"))
PAIRS = "search-checks-pairs"


def packet(profile, run, result, rule="target", case="safe", pin="mug"):
    return subprocess.run([sys.executable, "-IB", str(ROOT / checks["READER"]), "pair", run,
                           "--candidate", result["candidate_id"], "--rule", rule,
                           "--case=" + case, "--pin=" + pin], cwd=ROOT, timeout=8, check=True,
                          env=dict(os.environ, SIDEWORK_DATA_DIR=str(profile)), capture_output=True).stdout


def preview(press):
    press(b"\r", "› 2/4 · Lost")
    press(b"w", "p Pin win")
    press(b"p", "Pinned #3")
    press(b"c", "V1 · 3/4", "Pinned #3 · Still right")
    press(b"n", "› 1/4 · New regression")
    detail = press(b"\r", "Case ID · safe", "Actual · pine")
    assert "t Preview pair" in detail, detail
    return press(b"t", "Expected IDs disclosed", "Enter save", "Regression · safe", "Protected · mug")


def saved(profile, size):
    run = make_run(profile)
    result = candidate(profile, run, dict(helpers["SECOND"], safe="pine"))
    raw = packet(profile, run, result)
    digest = hashlib.sha256(raw).hexdigest()
    path = profile / PAIRS / (digest + ".json")
    with open_sets(profile, size) as (_, press):
        frame = preview(press)
        assert not path.parent.exists()
        assert all(item in frame for item in ("oak table", "pine", "striped mug", "stripe")), frame
        H["save"](size[0], "pair", frame)
        saved = press(b"\r", "Saved locally", PAIRS, digest[:12])
        assert (digest + ".json") in "".join(saved.split()), saved
        assert path.read_bytes() == raw and path.stat().st_mode & 0o777 == 0o600
        press(b"\x1b", "Case ID · safe", "t Preview pair")
        press(b"\x1b", "› 1/4 · New regression", "Pinned #3 · Still right")
    print("PASS", size, "· two disclosed examples, exact CLI bytes, permission and return")


def guarded(profile, size):
    run = make_run(profile)
    candidate(profile, run, dict(helpers["SECOND"], safe="pine"))
    with H["terminal"](ROOT, profile, *size, with_resize=True) as (fd, resize):
        see, press = H["controls"](fd, *size)
        checks["choose"](see, press)
        preview(press)
        press(b"\x1b", "Case ID · safe", "t Preview pair")
        os.write(fd, b"t\r")
        time.sleep(0.2)
        press(b"\x1b", "› 1/4 · New regression")
        press(b"\r", "t Preview pair")
        press(b"t", "Expected IDs disclosed", "Enter save")
        for keys in (b"\r\r", b"\rj", b"j\r", b"\t\r", b"\r\x1b[B", b"\x1b[A\r",
                     b"\x1b[13u\r", b"\r\x1b[13u", b"\x1b[200~\r\x1b[201~",
                     b"\x1b[13;1:3u\r", b"\x1b[13;1:2u\r", b"\x1b[13;5u\r", b"\x1b[97;5u\r",
                     b"\x1b[13;3u\r", b"\x1b[13;5u\x1b[13u", b"\x1b[13;1:3u\x1b[13u", b"\x1b[13;1:2u"):
            os.write(fd, keys)
            time.sleep(0.2)
            press(b"\x1b[F", "JSON including LF", "Enter save")
            press(b"\x1b[H", "Expected IDs disclosed", "Enter save")
        press(b"\t\x1b[13u", "Reading list")
        press(b"\t\x1b[13u", "Expected IDs disclosed", "Enter save")
        resize(33, 17)
        H["controls"](fd, 33, 17)[0]("Enlarge pane")
        os.write(fd, b"\r")
        resize(*size)
        see("Enter save", "Regression · safe")
        assert not (profile / PAIRS).exists()
        file = profile / "search-checks" / run / "candidate-1.json"
        clean = file.read_bytes()
        file.write_bytes(clean.replace(b"pine", b"PRIVATE"))
        failed = press(b"\r", "Checks unavailable", "r Retry")
        assert not (profile / PAIRS).exists() and "PRIVATE" not in failed and "Enter save" not in failed
        file.write_bytes(clean)
        press(b"r", "› 1/4 · New regression", "Pinned #3")
        press(b"\r", "t Preview pair")
        press(b"t", "Enter save")
        press(b"\r", "Saved locally")
    print("PASS", size, "· grouped keys, paste, repeat, Tab, resize, changed answer and exact recovery")


def conflicts(profile, size):
    run = make_run(profile)
    result = candidate(profile, run, dict(helpers["SECOND"], safe="pine"))
    raw = packet(profile, run, result)
    path = profile / PAIRS / (hashlib.sha256(raw).hexdigest() + ".json")
    with open_sets(profile, size) as (see, press):
        preview(press)
        other = profile / "outside"
        other.mkdir()
        path.parent.symlink_to(other)
        press(b"\r", "File unavailable")
        assert not list(other.iterdir())
        path.parent.unlink()
        path.parent.mkdir(mode=0o700)
        path.write_bytes(b"PRIVATE")
        press(b"\x1b", "t Preview pair")
        conflict = press(b"t", "File unavailable")
        assert "PRIVATE" not in conflict and "Enter save" not in conflict
        assert path.read_bytes() == b"PRIVATE"
        path.unlink()
        path.symlink_to(other / "do-not-write")
        press(b"\x1b", "t Preview pair")
        press(b"t", "File unavailable")
        assert not list(other.iterdir())
        path.unlink()
        press(b"\x1b", "t Preview pair")
        press(b"t", "Enter save")
        press(b"\r", "Saved locally")
        assert path.read_bytes() == raw
        modified = path.stat().st_mtime_ns
        press(b"\x1b", "t Preview pair")
        existing = press(b"t", "Local copy", "Verified JSON")
        assert "Enter save" not in existing and "Saved locally" not in existing
        assert path.stat().st_mtime_ns == modified
        press(b"\x1b[F", "JSON including LF", "Local ·")
        path.unlink()
        lost = see("File unavailable · Home")
        assert "Saved locally" not in lost and "Enter save" not in lost and not path.exists()
    print("PASS", size, "· redirect and overwrite refused, exact reuse, withdrawn missing copy")


def locked(profile, size):
    run = make_run(profile)
    candidate(profile, run, dict(helpers["SECOND"], safe="pine"))
    view = profile / "search-checks-view" / run
    with open_sets(profile, size) as (_, press):
        preview(press)
        fd = os.open(view, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            press(b"\r", "File unavailable")
            assert not (profile / PAIRS).exists()
        finally:
            os.close(fd)
        press(b"\x1b", "t Preview pair")
        press(b"t", "Enter save")
        press(b"\r", "Saved locally")
        file, = (profile / PAIRS).iterdir()
        original = file.read_bytes()
        for path in (file, file.parent):
            mode = path.stat().st_mode & 0o777
            path.chmod(mode | 0o044)
            try:
                press(b"\x1b", "t Preview pair")
                rejected = press(b"t", "File unavailable")
                assert "Saved locally" not in rejected and "Enter save" not in rejected
                assert file.read_bytes() == original
            finally:
                path.chmod(mode)
    print("PASS", size, "· competing writer and exposed destination withheld, original copy preserved")


def failed_sync(profile, size):
    run = make_run(profile)
    result = candidate(profile, run, dict(helpers["SECOND"], safe="pine"))
    raw = packet(profile, run, result)
    app = profile.parent / "app"
    H["first"]["copy_app"](app)
    (app / "desktop/search-review-save.py").symlink_to(ROOT / "desktop/search-review-save.py")
    # Simulate an I/O failure after writing the bytes, before they have been confirmed durable.
    (app / "desktop/search-checks-publish.py").write_text(f"""
import os, runpy, stat
sync = os.fsync
def fail_file(fd):
    if stat.S_ISREG(os.fstat(fd).st_mode):
        raise OSError("sync failed")
    sync(fd)
os.fsync = fail_file
runpy.run_path({str(ROOT / 'desktop/search-checks-publish.py')!r}, run_name='__main__')
""")
    with H["terminal"](app, profile, *size) as fd:
        see, press = H["controls"](fd, *size)
        checks["choose"](see, press)
        preview(press)
        press(b"\r", "Save unconfirmed")
        refreshed = see("Local copy", "Save unconfirmed")
        assert "Saved locally" not in refreshed and "Enter save" not in refreshed
        path, = (profile / PAIRS).iterdir()
        assert path.read_bytes() == raw
    print("PASS", size, "· exact bytes after failed file sync never become a confirmed save")


def alternate_pin(profile, size):
    rows = [dict(zip(("id", "query", "expected", "before", "after"), row)) for row in checks["SAMPLE"]]
    rows[0]["alternatives"] = ["other-oak"]
    rows[2]["alternatives"] = ["ruby", "stripe-" + "z" * 57]
    rows[3]["alternatives"] = ["unrelated"]
    path = profile.parent / "approved.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    run = checks["cli"](profile, "import", path, "--name", "Approved")["run_id"]
    result = candidate(profile, run, dict(helpers["SECOND"], safe="pine", mug="ruby"))
    raw = packet(profile, run, result, "accepted")
    digest = hashlib.sha256(raw).hexdigest()
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 2/4 · Lost")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #3")
        press(b"c", "V1 · 2/4", "Pinned #3 · Lost win")
        press(b"n", "› 1/4 · New regression")
        assert "t Preview pair" not in press(b"\r", "Case ID · safe", "Actual · pine")
        press(b"\x1b", "› 1/4 · New regression")
        press(b"a", "V1 · 3/4", "Pinned #3 · Still right")
        press(b"\r", "t Preview pair")
        frame = press(b"t", "Enter save", "Protected · mug", "Actual · ruby")
        assert "Approved alternative" in frame, frame
        assert "unrelated" not in frame and b"unrelated" not in raw
        press(b"\x1b[F", "JSON including LF", digest[:12])
        press(b"\r", "Saved locally", digest[:12])
        assert (profile / PAIRS / (digest + ".json")).read_bytes() == raw
    print("PASS", size, "· protected alternative disclosed at first sight, other cases stay private")


if __name__ == "__main__":
    if not (ROOT / checks["READER"]).is_file():
        print("SKIP disclosed examples · separate local reader not installed")
    else:
        for size in H["SIZES"]:
            for test in (saved, guarded, conflicts, locked, failed_sync, alternate_pin):
                with TemporaryDirectory() as directory:
                    test(Path(directory) / "library", size)
