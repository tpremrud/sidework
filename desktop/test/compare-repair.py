"""A real Ink pane and worker, with a private fake executable in place of Codex."""

import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import sys
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch

ui = runpy.run_path(str(Path(__file__).with_name("compare.py")))
H, ROOT, choose = ui["H"], ui["ROOT"], ui["choose"]
ENTER, ESC, TAB = b"\r", b"\x1b", b"\t"


def runs(profile):
    with sqlite3.connect(profile / "comparisons/index.sqlite3") as db:
        return db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]


def recipient(folder):
    stub = folder / "codex"
    code = runpy.run_path(str(ROOT / "runtime/test_comparison_repair.py"))["STUB"]
    stub.write_text("#!" + sys.executable + " -I\n" + code)
    stub.chmod(0o700)
    (folder / ".codex").mkdir()
    shutil.copyfile(ROOT / "examples/compare/search/repaired.py", folder / "answer")
    node = Path(shutil.which("node")).resolve()
    (folder / "node").symlink_to(node)
    return patch.dict(os.environ, {
        "PATH": str(folder) + ":/usr/bin:/bin",
        "HOME": str(folder),
        "CODEX_HOME": str(folder / ".codex"),
        "TMPDIR": str(folder), "LANG": "en_US.UTF-8",
    }, clear=True)


def cancellation(fd, resize, size, see, press, folder):
    press(b"t", "Prepare repair", "q006", "q002", "c Ask Codex", "Enter save")
    press(b"o", "Outgoing request", "ChatGPT", "low effort")
    press(ESC, "c Ask Codex")
    for key in (b"cc", b"\x1b[200~c\x1b[201~", b"c\r"):
        os.write(fd, key)
        time.sleep(0.18)
        assert not (folder / "sent").exists()
    press(TAB, "Reading list")
    press(TAB, "q006", "Preview for Codex")
    press(b"t", "c Ask Codex")
    other = (95, 28) if size[0] == 34 else (34, 18)
    resize(*other)
    H["controls"](fd, *other)[0]("q006", "Preview for Codex")
    resize(*size)
    see("q006", "Preview for Codex")
    assert not (folder / "sent").exists()


def exercise(folder, size):
    profile = folder / "lib"
    hold = folder / "wait"
    hold.touch()
    original = ROOT / "examples/compare/search/a.py"
    before = original.read_bytes()
    terminal = H["terminal"]
    with recipient(folder):
        assert Path(shutil.which("codex")) == folder / "codex"
        try:
            with terminal(ROOT, profile, *size, with_resize=True) as (fd, resize):
                see, press = choose(fd, size)
                press(b"1", "8 cases", "Enter run")
                press(ENTER, "6/8", "REVIEW", "q001")
                press(b"n", "q006", "t  Choose a pass")
                press(b"t", "Protect a passing case", "q006", "q007", "p Pin")
                press(ESC, "q006", "Choose a pass")
                press(b"t", "p Pin")
                press(b"p", "q006", "KEEP", "q007", "Preview for Codex")
                press(b"w", "q007", "Unpin")
                press(b"p", "Pin this result")
                for case in ("q008", "q001", "q002"):
                    press(b"j", case)
                press(b"p", "KEEP", "q002")
                press(b"n", "q006", "KEEP", "q002", "Preview for Codex")
                cancellation(fd, resize, size, see, press, folder)
                press(b"t", "c Ask Codex")
                press(b"c", "Codex working", "q006", "q002")
                press(ESC, "Codex working", "KEEP")
                press(TAB, "Reading list")
                press(TAB, "Codex working", "q006")
            # Quit and reopen while the recipient is still waiting.
            with terminal(ROOT, profile, *size) as fd:
                see, press = choose(fd, size)
                press(ENTER, "q006", "KEEP", "Codex working")
                press(b"j", "q007", "u Find")
                hold.unlink()
                # The new reply never hijacks a different selection.
                frame = press(b"a", "Local run", "Keep brand")
                assert "Archil" not in frame
                press(ESC, "q007")
                press(b"u", "q006", "Fix ready", "q002")
                press(b"t", "Enter review diff")
                press(ENTER, "Check revision", "a.py", "Enter run", "permissions")
                os.write(fd, ENTER + ENTER)
                time.sleep(0.25)
                assert runs(profile) == 1
                press(ESC, "Fix ready", "Enter review diff")
                press(ENTER, "Check revision", "Enter run")
                [proposal] = (profile / "comparisons/repairs").glob("*/*.py")
                original_reply = proposal.read_bytes()
                stat = proposal.stat()
                proposal.write_bytes(b" " + original_reply[1:])
                os.utime(proposal, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                try:
                    press(ENTER, "Comparison unavailable", "No grade shown")
                    assert runs(profile) == 1
                finally:
                    proposal.write_bytes(original_reply)
            assert runs(profile) == 1
            with terminal(ROOT, profile, *size) as fd:
                see, press = choose(fd, size)
                press(ENTER, "Fix ready", "q006", "q002")
                press(b"t", "Enter review diff")
                press(ENTER, "Check revision", "Enter run")
                press(b"\x1b[F", "Plan ·")
                press(ENTER, "7/8", "Pair passed", "q006", "KEEP", "REVIEW")
                press(b"n", "q005", "backpack", "FIX", "q002", "Prior pair")
                press(b"a", "Local run", "Checked 2 cases", "Reused")
                press(b"a", "q005", "KEEP")
            [prompt] = (folder / "sent").read_text().splitlines()
            packet = json.loads(json.loads(prompt))
            assert packet["source"] == before.decode()
            assert packet["fix"]["id"] == "q006" and packet["protect"]["id"] == "q002"
            assert len(packet["examples"]) == 2 and "q005" not in prompt
            assert original.read_bytes() == before and runs(profile) == 2
        finally:
            hold.unlink(missing_ok=True)


def failed_command(folder, size):
    profile = folder / "lib"
    with recipient(folder):
        stub = folder / "codex"
        stub.write_text(stub.read_text() + "\nraise SystemExit('sensitive diagnostic')\n")
        with H["terminal"](ROOT, profile, *size) as fd:
            see, press = choose(fd, size)
            press(b"1", "8 cases", "Enter run")
            press(ENTER, "6/8", "q001")
            press(b"j", "q002", "Pin this result")
            press(b"p", "KEEP")
            press(b"n", "q006", "Preview for Codex")
            press(b"t", "c Ask Codex")
            os.write(fd, b"c")
            page = see("No usable reply", "Codex command failed", "No automatic retry")
            assert "sensitive" not in page and "Ask Codex" not in page
            press(ESC, "6/8", "No usable reply")
        with H["terminal"](ROOT, profile, *size) as fd:
            _, press = choose(fd, size)
            press(ENTER, "6/8", "No usable reply", "q002", "q006")
            press(b"t", "Codex command failed", "v Check revision")
            os.write(fd, b"c")
            time.sleep(0.15)
            press(ESC, "6/8", "No usable reply")
        assert runs(profile) == 1
        assert len((folder / "sent").read_text().splitlines()) == 1


def context_sensitive(folder, size):
    # This fixture drops both leak probes only in the full context, under
    # the very same rule that just passed both disclosed examples.
    selector = (ROOT / "examples/compare/ci/revised.py").read_text().split("with open(")[0]
    path = folder / "adaptive.py"
    path.write_text(selector + """
cases = json.load(open(sys.argv[1]))["cases"]
print(json.dumps({
    row["id"]: select(row["title"]) and (len(cases) < 5 or "/leakers/" not in row["title"])
    for row in cases
}))
""")
    with H["terminal"](ROOT, folder / "lib", *size) as fd:
        _, press = choose(fd, size)
        press(b"2", "Enter run")
        press(ENTER, "Skip leak probes", "root")
        press(b"p", "KEEP", "root")
        press(b"n", "FIX", "probe1")
        press(b"t", "Prepare repair")
        press(ENTER, "Repair saved")
        press(b"v", "Revised .py")
        press(b"\x1b[200~" + os.fsencode(path) + b"\x1b[201~", "py▏")
        press(ENTER, "Check revision", "Enter run")
        press(ENTER, "7/9", "Pair pass → full suite fail", "probe1", "KEEP")
        press(b"i", "Pair → full suite · standard",
              "Pair · probe1 · Pass → Fail", "Pair · root · Pass → Pass")


if __name__ == "__main__":
    for dims in H["SIZES"]:
        with TemporaryDirectory() as folder:
            exercise(Path(folder).resolve(), dims)
        print("PASS", dims, "one simulated request, deferred diff, changed file blocked, two runs", flush=True)
        for check in (failed_command, context_sensitive):
            with TemporaryDirectory() as folder:
                check(Path(folder).resolve(), dims)
            print("PASS", dims, check.__name__, flush=True)
