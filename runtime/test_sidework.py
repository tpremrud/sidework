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

    def cli(self, command, *args, error=None):
        env = {**os.environ, "SIDEWORK_DATA_DIR": str(self.home.parent / "client")}
        completed = subprocess.run([sys.executable, "-B", str(HERE / "sidework.py"), command, *args],
                                   capture_output=True, text=True, env=env)
        if error is not None:
            self.assertEqual(completed.returncode, 1, completed.stderr)
            self.assertIn(error, json.loads(completed.stderr)["error"])
            return
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return json.loads(completed.stdout)

    def selection_args(self, path, task):
        return ["Snake", str(self.root), "--file", "check.py", "--file", path,
                "--check", "check.py", "--task", task, "--auto"]

    def test_run_and_sync_only_use_the_project_selected_by_the_client(self):
        args = self.selection_args("handoff.md", "Existing project")
        self.cli("configure", *args)
        shown = self.cli("projects")[0]["config_digest"]
        self.cli("configure", *args, "--backend", "archil", "--region", "offline", "--disk", "fixture")
        replacement = self.cli("projects")[0]["config_digest"]
        self.assertNotEqual(shown, replacement)
        for command in ("run", "sync"):
            self.cli(command, "Snake", "--expect-config", shown, error="Project settings changed")
        self.assertEqual(self.cli("runs"), [])
        self.cli("configure", *args)
        for command in ("run", "sync"):
            receipt = self.cli(command, "Snake", "--expect-config", shown)
            self.assertEqual(self.cli("show", receipt["id"])["backend"], "local")
            self.assertIn("id", self.cli(command, "Snake"))

    def test_stale_project_precondition_is_checked_before_read_and_under_write_lock(self):
        from store import config_digest, save_project

        peer = connect(self.home)
        self.addCleanup(peer.close)
        shown = config_digest("Snake", self.config)
        replacement = dict(self.config, backend="archil", region="offline", disk="fixture")

        def replace_project(config):
            with peer:
                save_project(peer, "Snake", config)

        def change_during_read(config):
            result = read_selection(config)
            replace_project(replacement)
            return result

        for explicit in (True, False):
            with self.subTest(explicit=explicit):
                replace_project(replacement)
                with patch("store.read_selection") as read:
                    with self.assertRaisesRegex(ValueError, "Project settings changed"):
                        submit(self.db, "Snake", None, explicit, expected_config=shown)
                    read.assert_not_called()
                replace_project(self.config)
                with patch("store.read_selection", side_effect=change_during_read):
                    with self.assertRaisesRegex(ValueError, "Project settings changed"):
                        submit(self.db, "Snake", None, explicit, expected_config=shown)
                for table in ("runs", "bundles", "latest_sync", "events"):
                    self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
                self.assertFalse(self.db.in_transaction)

    def test_confirming_two_previews_queues_each_selection_in_either_order(self):
        for order in [(0, 1), (1, 0)]:
            with self.subTest(order=order):
                a = self.selection_args("handoff.md", f"Task A in order {order}")
                b = self.selection_args("ignore", f"Task B in order {order}")
                selections = [a, b]
                previews = [self.cli("preview", *args) for args in selections]
                for index in order:
                    # A second console changes the shared registration just before Enter.
                    self.cli("configure", *selections[1 - index])
                    preview = previews[index]
                    receipt = self.cli("confirm", *selections[index], "--preview", preview["confirmation"])
                    run = self.cli("show", receipt["id"])
                    for record in [receipt, run]:
                        self.assertEqual(record["files"], preview["files"])
                        self.assertEqual(record["task"], preview["config"]["task"])
                        self.assertEqual(record["snapshot"], preview["snapshot"])
                    self.assertEqual(self.cli("serve", "--once")["processed"], run["id"])
                    worker_files = Path(self.cli("show", run["id"])["source"]) / "files"
                    self.assertEqual(sorted(path.name for path in worker_files.iterdir()), preview["files"])

    def test_confirm_requires_a_fresh_preview_when_files_or_settings_change(self):
        args = self.selection_args("handoff.md", "Original task")
        preview = self.cli("preview", *args)
        self.assertEqual(self.cli("runs"), [])
        self.assertEqual(self.cli("projects"), [])
        self.cli("confirm", *self.selection_args("handoff.md", "Changed task"), "--preview", preview["confirmation"],
                 error="preview again")
        (self.root / "handoff.md").write_text("Edited after preview")
        self.cli("confirm", *args, "--preview", preview["confirmation"], error="preview again")
        self.assertEqual(self.cli("runs"), [])
        self.assertEqual(self.cli("projects"), [])

    def test_confirm_replays_key_once_and_rejects_a_different_definition(self):
        a = self.selection_args("handoff.md", "Task A")
        b = self.selection_args("ignore", "Task B")
        previews = [self.cli("preview", *args) for args in [a, b]]
        first = self.cli("confirm", *a, "--preview", previews[0]["confirmation"], "--key", "confirmed")
        self.cli("configure", *b)
        repeat = self.cli("confirm", *a, "--preview", previews[0]["confirmation"], "--key", "confirmed")
        self.assertEqual(repeat, {**first, "duplicate": True})
        self.assertEqual(self.cli("projects")[0]["config"], previews[1]["config"])
        self.cli("confirm", *b, "--preview", previews[1]["confirmation"], "--key", "confirmed", error="different inputs")
        self.assertEqual([run["id"] for run in self.cli("runs")], [first["id"]])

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

    def test_manual_run_of_current_revision_preserves_the_automatic_receipt(self):
        first = self.sync()
        manual = submit(self.db, "Snake", None, True)["id"]
        self.assertNotEqual(first, manual)
        self.assertEqual(first, self.sync())
        self.check.write_text("print('second')\n")
        submit(self.db, "Snake", None, True)
        self.check.write_text("print('first')\n")
        self.assertNotEqual(first, self.sync())

    def test_changed_or_missing_output_before_acceptance_has_unknown_effects(self):
        original = Backend.call
        for change in ["corrupt", "remove"]:
            with self.subTest(change=change):
                def alter_before_read(backend, role, attempt, payload):
                    if role == "read":
                        artifact = Path(backend.source(attempt)) / "result.txt"
                        if change == "remove":
                            artifact.unlink()
                        else:
                            artifact.write_text("changed")
                    return original(backend, role, attempt, payload)
                run = submit(self.db, "Snake", None, True)["id"]
                with patch.object(Backend, "call", alter_before_read):
                    work_one(self.db, self.home)
                observed = self.read(run)
                self.assertEqual(observed["status"], "unknown")
                self.assertIsNone(observed["result"])
                self.assertIn("verify result", observed["error"])
                with self.assertRaisesRegex(ValueError, "Review external effects"):
                    reconcile(self.db, run, confirmed=False)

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

    def test_successful_retry_updates_the_project_source_and_reopens_the_result(self):
        run = self.sync()
        call = Backend.call

        def fail_check(instance, role, location, payload):
            if role == "check":
                return {"failure": "check temporarily failed"}
            return call(instance, role, location, payload)

        with patch.object(Backend, "call", fail_check):
            self.assertEqual(work_one(self.db, self.home), run)
        failed = self.read(run)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(self.db.execute("SELECT accepted_source FROM projects").fetchone()[0], failed["source"])

        reconcile(self.db, run, confirmed=False)
        self.assertEqual(work_one(self.db, self.home), run)
        reopened = connect(self.home)
        self.addCleanup(reopened.close)
        self.db = reopened
        result = self.read(run)
        accepted = reopened.execute("SELECT accepted_source,accepted_snapshot,accepted_seq FROM projects").fetchone()
        self.assertEqual((result["status"], result["attempt"], result["result"]), ("ready", 2, "first\n"))
        self.assertEqual(tuple(accepted), (result["source"], result["snapshot"], result["sequence"]))
        self.assertEqual(Path(result["artifact"]).parent, Path(accepted["accepted_source"]))

    def test_stale_stage_cannot_replace_the_current_attempt_source(self):
        run = self.sync()
        call = Backend.call

        def retry_before_first_verification_returns(instance, role, location, payload):
            response = call(instance, role, location, payload)
            if role == "verify" and location == f"{run}/1":
                # Reconcile the interrupted attempt before its verified stage reaches SQLite.
                self.assertTrue(fence(self.db, run, 1, "unknown", "interrupted"))
                reconcile(self.db, run, confirmed=True)
                self.assertEqual(work_one(self.db, self.home), run)
            return response

        with patch.object(Backend, "call", retry_before_first_verification_returns):
            self.assertEqual(work_one(self.db, self.home), run)
        result = self.read(run)
        accepted_source = self.db.execute("SELECT accepted_source FROM projects").fetchone()[0]
        self.assertEqual((result["status"], result["attempt"]), ("ready", 2))
        self.assertEqual(accepted_source, result["source"])
        self.assertEqual(Path(accepted_source).name, "2")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events WHERE attempt=1 AND phase='worker-start'").fetchone()[0], 0)

    def test_retrying_an_older_revision_cannot_replace_the_newer_project_source(self):
        older = self.sync()
        self.check.write_text("print('newer')\n")
        newer = self.sync()
        call = Backend.call

        def fail_older_check(instance, role, location, payload):
            if role == "check" and location == f"{older}/1":
                return {"failure": "check temporarily failed"}
            return call(instance, role, location, payload)

        with patch.object(Backend, "call", fail_older_check):
            self.assertEqual(work_one(self.db, self.home), older)
        self.assertEqual(work_one(self.db, self.home), newer)
        reconcile(self.db, older, confirmed=False)
        self.assertEqual(work_one(self.db, self.home), older)
        self.assertEqual((self.read(older)["attempt"], self.read(older)["result"]), (2, "first\n"))
        current = self.read(newer)
        accepted = self.db.execute("SELECT accepted_source,accepted_snapshot,accepted_seq FROM projects").fetchone()
        self.assertEqual(tuple(accepted), (current["source"], current["snapshot"], current["sequence"]))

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

    def test_large_history_lists_metadata_and_opens_one_verified_report(self):
        self.check.write_text("print('R' * 65536, end='')\n")
        run = self.sync()
        work_one(self.db, self.home)
        card = self.read(run)
        self.assertEqual(len(card["result"]), 65536)
        # Each completed run has its own accepted result file.
        for index in range(128):
            clone = str(index)
            with self.db:
                self.db.execute("""INSERT INTO runs
                    (id,reqkey,definition,project,config,snapshot,kind,status,submitted_at,attempt,artifact,receipt)
                    SELECT ?,?,definition,project,config,snapshot,kind,status,submitted_at,attempt,artifact,receipt
                    FROM runs WHERE id=?""", (clone, "test-" + clone, run))
            target = self.home / "results" / clone / "1"
            target.parent.mkdir()
            os.link(self.home / "results" / run / "1", target)
        # Expose the temporary controller state through the normal CLI data root.
        (self.home.parent / "runtime").symlink_to(self.home, target_is_directory=True)
        env = {**os.environ, "SIDEWORK_DATA_DIR": str(self.home.parent)}
        def cli(*args):
            return subprocess.check_output([sys.executable, "-B", str(HERE / "sidework.py"), *args], env=env)
        self.assertGreater(len(cli("runs")), 8 * 1024 * 1024)
        metadata = cli("runs", "--metadata-only")
        self.assertLess(len(metadata), 1024 * 1024)
        rows = json.loads(metadata)
        self.assertEqual(len(rows), 129)
        self.assertTrue(all(row["result"] is None for row in rows))
        self.assertEqual(json.loads(cli("show", rows[0]["id"]))["result"], card["result"])


if __name__ == "__main__":
    unittest.main()
