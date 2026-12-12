"""Exercise lost receipt acknowledgements and a visible change while cancel is open. No provider."""
import fcntl
import json
import os
from pathlib import Path
import runpy
import select
import shutil
import signal
import struct
import subprocess
import termios
import sys
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "runtime"))
from experiment_executor import run_local, work
from experiment_plan import plan
from experiment_store import database, jobs, read_runs, save, submit

H = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))


class Recovery(unittest.TestCase):
    def shortDescription(self):
        return f"{self.width}×{self.height}, receipt exists = {self.saved}"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name).resolve()
        self.env = patch.dict(os.environ, {"HOME": str(self.parent), "PATH": os.environ["PATH"]}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.library = self.parent / "library"
        self.home = self.library / "runtime"
        folder = self.parent / "input"
        shutil.copytree(ROOT / "examples/experiments", folder, ignore=shutil.ignore_patterns("results"))
        self.manifest, self.cases = plan(folder / "customs.yml")
        self.run, _ = submit(self.home, self.manifest, self.cases, "a" * 32)
        self.data = folder / "results" / self.run

    def show(self, keys, *words):
        if keys:
            os.write(self.fd, keys)
        ready = lambda frame: all(word in frame for word in words)
        if self.width >= 34:
            return H["read_frame"](self.fd, self.width, self.height, ready)
        # Below 34 columns Ink omits a gap in the application header.
        deadline = time.monotonic() + 6
        received = bytearray()
        while time.monotonic() < deadline:
            if select.select([self.fd], [], [], 0.1)[0]:
                received.extend(os.read(self.fd, 65536))
                text = H["CSI"].sub(b"", received).decode(errors="replace").replace("\r", "")
                frame = text[text.rfind("  SideWork"):].strip("\n")
                if len(frame.splitlines()) == self.height and ready(frame):
                    return frame
        self.fail("Missing narrow frame " + repr(words))

    def open_run(self, width, height):
        self.width, self.height = width, height
        terminal = H["terminal"](ROOT, self.library, width, height)
        popen = subprocess.Popen

        def watch(*args, **kwargs):
            self.child = popen(*args, **kwargs)
            return self.child

        with patch("subprocess.Popen", side_effect=watch):
            self.fd = terminal.__enter__()
        self.addCleanup(terminal.__exit__, None, None, None)
        self.show(None, "› Snake")
        for _ in range(3):
            self.show(b"j", "› ")
        self.show(b"j", "› Run experiment")
        self.show(b"\r", "Saved runs")
        history = self.show(b"j", "› " + self.run[:6])
        self.assertLess(history.index(self.manifest["spec"]["name"][:10]), history.index(self.run[:6]))
        return self.show(b"\r", self.run[:6], "Inspect pair")

    def test_full_disk_or_lost_reply(self):
        def fault(manifest, run, name, data):
            if name != "receipt.json" or self.saved:
                value = save(manifest, run, name, data)
                if name != "receipt.json":
                    return value
            raise OSError("lost reply" if self.saved else "disk full")

        with patch("experiment_executor.save", fault):
            work(self.home, self.run)
        path = self.data / "receipt.json"
        original = (path.stat().st_ino, path.read_bytes()) if self.saved else None
        frame = self.open_run(self.width, self.height)
        self.assertIn("u Save receipt", frame)
        self.assertNotIn("matched", frame)
        self.assertNotIn("Done ·", frame)
        self.assertIn("Saved", frame)
        self.assertIn("Receipt pending", frame)
        self.show(b"d", "Receipt pending")
        self.show(b"\x1b", "u Save receipt")
        self.show(b"u", "4 of 4 graded", "4 matched")
        result = read_runs(self.home, self.run)
        self.assertEqual(result, json.loads(path.read_bytes()))
        self.assertEqual(sum(e["state"] == "started" for e in result["events"]), 1)
        if original:
            self.assertEqual(original, (path.stat().st_ino, path.read_bytes()))

    def open_intercepted_run(self, running=False, paused=False):
        manifest, cases = plan(self.parent / "input/refunds-archil.yaml")
        self.manifest = manifest
        self.run, _ = submit(self.home, manifest, cases, "b" * 32, approved_id="c" * 32)
        self.attempts = self.parent / "attempts"
        self.screen = self.parent / "frame.json"
        if running:
            from experiment_executor import controller
            with controller(self.home, self.run):
                with database(self.home, create=True) as db, db:
                    db.execute("UPDATE experiments SET status='running' WHERE id=?", (self.run,))
                self.screen.write_text(json.dumps(read_runs(self.home, self.run)))
        if paused:
            record = read_runs(self.home, self.run)
            record.update(status="interrupted", started_at=record["submitted_at"], model_calls=2)
            for job in record["jobs"]:
                job["state"] = "saved"
            record["events"].append({"state": "paused_after_save"})
            self.screen.write_text(json.dumps(record))
        shim = self.parent / "intercept"
        shim.write_text("""#!/usr/bin/env python3
from pathlib import Path
import json, os, sys
args = sys.argv[1:]
screen = Path.home() / "frame.json"
if screen.exists() and args[2:4] == ["experiment", "show"]:
    print(screen.read_text())
elif args[2:4] == ["experiment", "resume"]:
    with (Path.home() / "attempts").open("a") as stream:
        print(args[4], file=stream)
    print(json.dumps({"id": args[4]}))
else:
    os.execv(sys.executable, [sys.executable, *args])
""")
        shim.chmod(0o700)
        with patch.object(sys, "executable", str(shim)):
            return self.open_run(self.width, self.height)

    def resize(self, width, height):
        self.width, self.height = width, height
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
        self.child.send_signal(signal.SIGWINCH)

    def test_resize_withholds_paid_action_until_a_new_review(self):
        size = self.width, self.height
        self.open_intercepted_run()
        self.show(b"u", "y Start queued", "$1.20", "2024-06-12")
        for width in (34, 30):
            self.resize(width, 9)
            self.show(None, "u Review live")
            frame = self.show(b"\x1b[117u\x1b[121u", "Enlarge", "Esc Back")
            self.assertNotIn("y Start queued", frame)
            os.write(self.fd, b"y")
            time.sleep(0.21)
            self.assertFalse(self.attempts.exists())
            self.resize(*size)
            self.show(None, "u Review live")
            os.write(self.fd, b"y")
            time.sleep(0.2)
            self.assertFalse(self.attempts.exists())
            self.show(b"u", "y Start queued", "$1.20", "documents", "with-note")
        self.show(b"y", "u Review live")
        self.assertEqual(self.attempts.read_text().splitlines(), [self.run])

    def test_held_key_cannot_pay_after_a_resize(self):
        size = self.width, self.height
        frame = self.open_intercepted_run(paused=True)
        self.assertIn("u Verify saved", frame)
        self.assertIn("Paid check", frame)
        self.resize(34, 9)
        self.show(None, "Enlarge")
        os.write(self.fd, b"u")
        time.sleep(0.2)
        self.assertFalse(self.attempts.exists())
        self.resize(*size)
        self.show(None, "Paid check", "u Review live")
        os.write(self.fd, b"\x1b[117;1:2u")
        time.sleep(0.3)
        self.assertFalse(self.attempts.exists(), "Held key tried to continue verification")
        # Legacy terminals may report auto-repeat as a succession of plain key presses.
        self.show(b"u", "Continue on Archil?", "y Continue", "documents", "with-note")
        os.write(self.fd, b"u")
        time.sleep(0.2)
        self.assertFalse(self.attempts.exists())
        self.show(b"y", "u Review live")
        self.assertEqual(self.attempts.read_text().splitlines(), [self.run])

    def test_controller_stopped_while_a_running_screen_is_visible(self):
        frame = self.open_intercepted_run(running=True)
        self.assertIn("Running", frame)
        self.assertEqual(read_runs(self.home, self.run)["status"], "interrupted")
        os.write(self.fd, b"u")
        time.sleep(0.35)
        self.assertFalse(self.attempts.exists(), "A stale screen tried to start paid work")
        self.assertNotIn("u Resume", frame)
        self.screen.unlink()
        self.show(None, "u Review live")
        self.show(b"u", "Continue on Archil?", "$1.20")
        self.assertFalse(self.attempts.exists())
        self.show(b"y", "u Review live")
        self.assertEqual(self.attempts.read_text().splitlines(), [self.run])

    def test_starting_queued_live_work_requires_fresh_review(self):
        frame = self.open_intercepted_run()
        attempts = self.attempts
        self.assertIn("u Review live", frame)
        self.show(b"\x1b[117u\x1b[121u", "Start queued", "$1.20", "cccccc")
        os.write(self.fd, b"\x1b[200~y\x1b[201~")
        time.sleep(0.18)
        self.assertFalse(attempts.exists())
        self.show(b"\t\x1b[121u", "Reading list")
        self.show(b"\t", "u Review live")
        self.show(b"u", "Start queued")
        self.show(b"\x1b[27u\x1b[121u", "u Review live")
        self.assertFalse(attempts.exists())
        self.show(b"u", "Start queued")
        self.show(b"\x1b[121u\x1b[121u", "u Review live")
        self.assertEqual(attempts.read_text().splitlines(), [self.run])
        self.assertEqual(read_runs(self.home, self.run)["status"], "queued")

    def check_return(self, screen):
        work(self.home, self.run)
        path = self.data / "job-2-attempt-1.json"
        original = path.read_bytes()
        receipt = (self.data / "receipt.json").read_bytes()
        self.open_run(self.width, self.height)
        if screen == "history":
            expected = ("› " + self.run[:6], "4 matched")
            self.show(b"\x1b", *expected)
        else:
            expected = ("› 2025-04-16", "4 matched")
            self.show(b"j", *expected)
            if screen == "pair":
                expected = ("2025-04-16", "Today 203", "· Match", "a Attempts")
                self.show(b"\r", *expected)
        self.show(b"\t", "Earthrise")
        if screen == "pair":
            path.unlink()
        else:
            path.write_bytes(original[:-3] + bytes([original[-3] ^ 1]) + original[-2:])
        raw = bytearray()
        read = os.read

        def record(fd, size):
            data = read(fd, size)
            if fd == self.fd:
                raw.extend(data)
            return data

        def changed(frame):
            return ("Damaged" in frame or "Evidence unavailable" in frame
                    or "matched" in frame or "· Match" in frame)

        with patch("os.read", side_effect=record):
            os.write(self.fd, b"\t")
            frame = H["read_frame"](self.fd, self.width, self.height, changed)
        # A later repaint cannot make an earlier stale grade safe.
        self.assertNotIn(b"matched", raw)
        self.assertNotIn(b"Match", raw)
        self.assertIn("Damaged" if screen == "history" else "Evidence unavailable", frame)
        if screen == "pair":
            path.write_bytes(original)
            self.show(b"\r", *expected)
        else:
            self.show(b"\t", "Earthrise")
            path.write_bytes(original)
            self.show(b"\t", *expected)
        self.show(b"\t", "Earthrise")
        self.show(b"\t", *expected)
        self.assertEqual(receipt, (self.data / "receipt.json").read_bytes())

    def test_recheck_history_before_returning(self):
        self.check_return("history")

    def test_recheck_grid_before_returning(self):
        self.check_return("grid")

    def test_recheck_pair_before_returning(self):
        self.check_return("pair")

    def check_interruption(self, reason, step):
        initial = self.open_run(self.width, self.height)
        self.assertIn(reason, initial)
        self.assertNotIn("matched", initial)
        self.show(b"d", reason, step)
        self.show(b"\x1b", "Inspect pair")
        self.show(b"\r", "a Attempts")
        self.show(b"a", reason, step)

    def test_interruption_without_a_reservation_has_a_safe_reason(self):
        self.manifest, cases = plan(self.parent / "input/refunds-archil.yaml")
        self.run, _ = submit(self.home, self.manifest, cases, "b" * 32, approved_id="c" * 32)
        with patch("experiment_remote.connection") as connect:
            work(self.home, self.run)
            connect.assert_not_called()
        self.check_interruption("Check reservation", "Last · Controller started")

    def test_interruption_after_local_answers_names_the_receipt(self):
        with patch("experiment_executor.finish", side_effect=OSError("private folder")):
            work(self.home, self.run)
        self.check_interruption("Receipt save failed", "Last · 4 answers saved")

    def test_hidden_cancel_cannot_act_after_evidence_damage(self):
        with database(self.home) as db:
            first = jobs(db, self.run)[0]
        run_local(self.home, self.manifest, self.cases, first)
        self.open_run(self.width, self.height)
        self.show(b"x", "Cancel queued jobs?")
        path = self.data / "job-1-attempt-1.json"
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        self.show(None, "Evidence unavailable", "Enter Check again")
        os.write(self.fd, b"y")
        time.sleep(0.3)
        self.assertFalse(read_runs(self.home, self.run)["cancel_requested"])
        path.write_bytes(original)
        recovered = self.show(b"\r", "Saved", "Inspect pair")
        self.assertNotIn("Match", recovered)
        self.assertFalse(read_runs(self.home, self.run)["cancel_requested"])


if __name__ == "__main__":
    suite = unittest.TestSuite()
    for w, h in [(34, 18), (95, 28)]:
        for name, saved in [("test_full_disk_or_lost_reply", True), ("test_full_disk_or_lost_reply", False),
                            ("test_hidden_cancel_cannot_act_after_evidence_damage", False),
                            ("test_recheck_history_before_returning", False),
                            ("test_recheck_grid_before_returning", False),
                            ("test_recheck_pair_before_returning", False),
                            ("test_interruption_after_local_answers_names_the_receipt", False),
                            ("test_interruption_without_a_reservation_has_a_safe_reason", False),
                            ("test_held_key_cannot_pay_after_a_resize", False),
                            ("test_resize_withholds_paid_action_until_a_new_review", False),
                            ("test_controller_stopped_while_a_running_screen_is_visible", False),
                            ("test_starting_queued_live_work_requires_fresh_review", False)]:
            check = Recovery(name)
            check.width, check.height, check.saved = w, h, saved
            suite.addTest(check)
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
