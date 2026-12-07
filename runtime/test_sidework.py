import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from backend import Backend
from sidework import home_path
from store import connect, fence, read_selection, reconcile, register, submit, view, work_one

HERE = Path(__file__).resolve().parent


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "state"
        self.root = Path(temp.name) / "project"
        self.root.mkdir()
        self.check = self.root / "check.py"
        self.check.write_text("print('first')\n")
        (self.root / "handoff.md").write_text("Check the wall")
        (self.root / "ignore").write_text("unselected")
        self.config = {"backend": "local", "root": str(self.root), "task": "Check the wall", "check": "check.py",
                       "files": ["check.py", "handoff.md"], "args": [], "output": None, "auto": True}
        self.db = connect(self.home)
        self.addCleanup(self.db.close)
        register(self.db, "Snake", self.config)

    def sync(self, key=None):
        return submit(self.db, "Snake", key, False)["id"]

    def read(self, run):
        return view(self.home, self.db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone())

    def test_explicit_selection_pinned_between_queued_revisions(self):
        one = self.sync()
        self.check.write_text("print('second')\n")
        two = self.sync()
        self.assertEqual(two, self.sync())
        for run, expected in [(one, "first"), (two, "second")]:
            self.assertEqual(work_one(self.db, self.home), run)
            card = self.read(run)
            self.assertEqual(card["result"].strip(), expected)
            self.assertEqual(card["files"], ["check.py", "handoff.md"])
            files = {p.name for p in (Path(card["source"]) / "files").iterdir()}
            self.assertEqual(files, set(self.config["files"]))
        self.assertIsNone(work_one(self.db, self.home))

    def test_snapshot_only_until_owner_opts_in(self):
        register(self.db, "Snake", {**self.config, "auto": False})
        first = self.sync()
        work_one(self.db, self.home)
        self.assertEqual((self.read(first)["kind"], self.read(first)["status"]), ("sync", "ready"))
        one = submit(self.db, "Snake", "owner-1", True)
        self.assertFalse(one["duplicate"])
        self.assertEqual(submit(self.db, "Snake", "owner-1", True)["id"], one["id"])
        self.check.write_text("print(123)")
        with self.assertRaisesRegex(ValueError, "different inputs"):
            submit(self.db, "Snake", "owner-1", True)

    def test_restoring_a_revision_creates_a_new_sync_and_preserves_keyed_receipts(self):
        first = self.sync("initial-handoff")
        self.check.write_text("print('second')\n")
        second = self.sync()
        self.check.write_text("print('first')\n")
        self.assertEqual(self.sync("initial-handoff"), first)
        restored = self.sync()
        self.assertEqual(len({first, second, restored}), 3)
        self.assertEqual(self.sync(), restored)
        for run in [first, second, restored]:
            self.assertEqual(work_one(self.db, self.home), run)
        current = self.db.execute("SELECT accepted_snapshot,accepted_seq FROM projects").fetchone()
        self.assertEqual(tuple(current), (self.read(first)["snapshot"], self.read(restored)["sequence"]))
        self.assertEqual(self.read(restored)["result"], "first\n")

    def test_legacy_unkeyed_receipt_is_reused_only_while_current(self):
        first = self.sync()
        # Recreate the request-key format stored by the original controller.
        with self.db:
            self.db.execute("UPDATE runs SET reqkey='sync-' || definition WHERE id=?", (first,))
            self.db.execute("DROP TABLE latest_sync")
        reopened = connect(self.home)
        self.addCleanup(reopened.close)
        self.db = reopened
        self.assertEqual(self.sync(), first)
        self.check.write_text("print('second')\n")
        second = self.sync()
        self.check.write_text("print('first')\n")
        self.assertNotIn(self.sync(), [first, second])

    def test_declared_output_cannot_reuse_an_imported_result(self):
        self.check.write_text("pass\n")
        (self.root / "report.txt").write_text("old success")
        env = {**os.environ, "SIDEWORK_DATA_DIR": str(self.home.parent / "client")}
        cmd = [sys.executable, "-B", str(HERE / "sidework.py"), "preview", "Snake", str(self.root),
               "--file", "check.py", "--file", "report.txt", "--check", "check.py", "--task", "Check wall",
               "--output", "report.txt"]
        preview = subprocess.run(cmd, capture_output=True, text=True, env=env)
        self.assertNotEqual(preview.returncode, 0)
        self.assertIn("selected input", preview.stderr)
        # Previously saved configurations still pass through worker validation.
        register(self.db, "Snake", {**self.config, "files": ["check.py", "report.txt"], "output": "report.txt"})
        run = self.sync()
        work_one(self.db, self.home)
        self.assertEqual(self.read(run)["status"], "failed")
        self.assertIn("selected input", self.read(run)["error"])

    def test_rejected_new_import_preserves_accepted_revision(self):
        first = self.sync()
        work_one(self.db, self.home)
        self.check.write_text("print(2)")
        second = self.sync()
        call = Backend.call
        def interrupted(instance, role, *args):
            if role == "verify":
                raise ValueError("Missing manifest")
            return call(instance, role, *args)
        with patch.object(Backend, "call", interrupted):
            work_one(self.db, self.home)
        self.assertEqual(self.read(second)["status"], "failed")
        accepted = self.db.execute("SELECT accepted_snapshot FROM projects").fetchone()[0]
        self.assertEqual(accepted, self.read(first)["snapshot"])

    def test_scope_escapes_and_symlinks_are_rejected(self):
        for name in ["../outside", "/tmp/out", ".git/config", "."]:
            with self.assertRaises(ValueError):
                read_selection({**self.config, "files": [name]})
        (self.root / "link").symlink_to(self.check)
        with self.assertRaises(OSError):
            read_selection({**self.config, "files": ["link"]})

    def test_declared_text_file_and_blank_validation(self):
        self.check.write_text("print('   ')")
        one = self.sync(); work_one(self.db, self.home)
        self.assertEqual(self.read(one)["error"], "expected a text result")
        self.check.write_text("print('0 matches')")
        two = self.sync(); work_one(self.db, self.home)
        self.assertEqual(self.read(two)["result"], "0 matches\n")
        register(self.db, "Snake", {**self.config, "output": "out.txt"})
        missing = self.sync(); work_one(self.db, self.home)
        self.assertIn("declared output file", self.read(missing)["error"])
        self.check.write_text("open('out.txt','w').write('hello')")
        file = self.sync(); work_one(self.db, self.home)
        self.assertEqual(self.read(file)["result"], "hello")

    def test_selected_bash_and_args(self):
        (self.root / "run.sh").write_text('values=(alpha "$1"); printf "%s" "${values[1]}"')
        register(self.db, "Snake", {**self.config, "files": ["run.sh"], "check": "run.sh", "args": ["beta gamma"]})
        run = self.sync()
        work_one(self.db, self.home)
        self.assertEqual(self.read(run)["result"], "beta gamma")

    def test_reopen_with_altered_and_missing_artifacts(self):
        run = self.sync(); work_one(self.db, self.home)
        location = Path(self.read(run)["artifact"])
        location.write_text("other\n")
        self.assertEqual(self.read(run)["status"], "invalid")
        location.unlink()
        self.assertEqual(self.read(run)["status"], "invalid")

    def test_unknown_effects_need_reconciliation_and_stale_attempt_cannot_win(self):
        run = self.sync()
        call = Backend.call
        def lost_ack(instance, role, *args):
            out = call(instance, role, *args)
            if role == "check":
                raise ConnectionError("Acknowledgement lost")
            return out
        with patch.object(Backend, "call", lost_ack):
            work_one(self.db, self.home)
        self.assertEqual(self.read(run)["status"], "unknown")
        self.assertIsNone(work_one(self.db, self.home))
        with self.assertRaisesRegex(ValueError, "Review external effects"):
            reconcile(self.db, run, confirmed=False)
        reconcile(self.db, run, confirmed=True)
        with self.assertRaisesRegex(ValueError, "Only a failed or unknown"):
            reconcile(self.db, run, confirmed=True)
        work_one(self.db, self.home)
        self.assertFalse(fence(self.db, run, 1, "failed", "late response"))
        self.assertEqual((self.read(run)["status"], self.read(run)["attempt"]), ("ready", 2))

    def test_cli_restart_views_same_receipt(self):
        data = self.home.parent / "external"
        env = {**os.environ, "SIDEWORK_DATA_DIR": str(data)}
        def cli(*args):
            return json.loads(subprocess.check_output([sys.executable, "-B", str(HERE / "sidework.py"), *args], env=env))
        cli("configure", "Snake", str(self.root), "--file", "check.py", "--check", "check.py", "--task", "Check wall", "--auto")
        run = cli("sync", "Snake")["id"]
        self.assertEqual(cli("show", run)["status"], "queued")
        self.assertEqual(cli("serve", "--once")["processed"], run)
        card = cli("show", run, "--verify-source")
        self.assertTrue(card["verified_source"])
        self.assertEqual([e["phase"] for e in card["events"]], ["running", "worker-start", "ready"])


if __name__ == "__main__":
    unittest.main()
