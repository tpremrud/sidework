"""Exercise the real queue, receipt and recovery using an isolated provider double."""
from contextlib import closing, nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import uuid4

from experiment_executor import work
from experiment_store import cancel, read_runs, submit
from experiment_transport import Uncertain
from experiment_verifier import batch
from test_experiment_disk import Disk
from test_experiment_live import Approved
from worker import digest, encoded


class Workflow(Approved):
    def setUp(self):
        super().setUp()
        self.disk = Disk()
        self.log = []
        self.fault = None
        self.approval = self.reservation(self.manifest)
        self.approval.initialize()
        self.approval.intent("stage")
        self.approval.record("stage", "completed", output="verified")
        self.approval.transition("staging", "ready")
        key = uuid4().hex
        self.run_id = self.approval.claim(self.home, key)
        submit(self.home, self.manifest, self.cases, key, approved_id=self.run_id)
        self.saved = Path(self.manifest["results"]) / self.run_id
        for target, replacement in [("connection", lambda _: nullcontext((object(), self.disk))),
                                    ("call", self.dispatch)]:
            ctx = patch("experiment_remote." + target, replacement)
            ctx.start()
            self.addCleanup(ctx.stop)

    def dispatch(self, client, disk, release, name, command, paths, on_start=None):
        from experiment_producer import render
        def path(key, suffix):
            return self.document["prefix"] + "/" + paths[key] + "/" + suffix
        self.log.append(name)
        release.intent(name)
        release.record(name, "running")
        if on_start:
            on_start()
        if name.startswith("producer-"):
            slot = int(name[-1])
            self.assertEqual(set(paths), {"model", "runner", "input", "output"} | ({"note"} if slot == 1 else set()))
            self.assertIn("sha256sum -c", command)
            self.assertNotIn("{{", command)
            raw = disk.files[path("input", "request.json")]
            row = json.loads(raw)
            self.assertEqual((row["slot"], row["run"], row["attempt"]), (slot, self.run_id, 1))
            self.assertFalse({"answer", "note", "reference", "saved_answers"} & set(row["case"]))
            note = (self.folder / "treasury/analyst-v1.md").read_bytes() if slot else b""
            cells = [{"row": r["id"], "column": "today", "value": r["cells"]["today"]}
                     for r in row["case"]["rows"] if r["id"].endswith(("_EFT", "_CHECK"))]
            if self.fault == "title-case":
                for cell in cells:
                    cell["column"] = "Today"
            numbers = {"eft": 1290, "checks": 66, "issued": 1356 + slot}
            answer = json.dumps({"numbers": numbers, "evidence": cells})
            if self.fault == "bad-answer" and slot:
                answer = "invalid"
            if self.fault == "missing" and slot:
                release.record(name, "unknown")
                raise Uncertain("Missing acknowledgement")
            if self.fault == "same-machine":
                slot = 0
            data = encoded(dict(worker=str(slot) * 64, request_sha=digest(raw), note_sha=digest(note) if note else None,
                                prompt_sha=digest(render(row, note.decode()).encode()), start_ns=1000000000 + slot,
                                end_ns=3000000000 + slot, error=None, raw=answer, model_calls=1))
            response = digest(data)
            disk.put_object(path("output", "answer.json"), data)
            disk.put_object(path("output", "finished.sha256"), response.encode())
            if self.fault == "lost" and slot:
                release.record(name, "unknown")
                raise Uncertain("Lost acknowledgement after output")
        elif name.startswith("verify-"):
            self.assertFalse(set(paths) & {"model", "note", "output", "runner"})
            doc = json.loads(disk.files[path("input", "checks.json")])
            outputs = {s: disk.files[path("slot" + s, "answer.json")] for s in doc["expected"]}
            result = batch(doc, outputs, "b" * 64)
            if self.fault == "fabricated":
                result["entries"]["1"]["grade"]["passed"] = True
            response = encoded(result).decode()
        else:
            self.assertEqual((name.removesuffix("-readback"), paths), ("confirm-receipt", {"receipt": "receipt"}))
            response = "a" * 64 if self.fault == "wrong-hash" else digest(disk.files[path("receipt", "verified.json")])
        release.record(name, "completed", output=response)
        return response

    def advance(self):
        work(self.home, self.run_id)
        return read_runs(self.home, self.run_id)

    def test_checkpoint_then_reopen_same_bytes_without_a_second_model_call(self):
        first = self.advance()
        self.assertEqual(first["status"], "interrupted")
        self.assertEqual([j["state"] for j in first["jobs"]], ["saved", "saved"])
        self.assertEqual(first["model_calls"], 2)
        paths = sorted(self.saved.glob("job-*.json"))
        self.assertEqual(len(paths), 2)
        files = [(p.stat().st_ino, p.read_bytes()) for p in paths]
        final = self.advance()
        self.assertEqual((final["status"], final["graded"], final["passed"]), ("complete", 2, 1))
        self.assertEqual((final["model_calls"], final["peak"]), (2, 2))
        self.assertEqual([j["answer"]["issued"] for j in final["jobs"]], [1356, 1357])
        self.assertTrue(all(j["evidence_ok"] and j["attempt"] == 1 for j in final["jobs"]))
        self.assertEqual(final["jobs"][0]["reference"]["issued"], 1356)
        self.assertIn("recovering", [e["state"] for e in final["events"]])
        receipt = self.saved / "archil-receipt.json"
        saved = receipt.read_bytes()
        self.assertEqual(saved, self.disk.files[self.document["prefix"] + "/receipt/verified.json"])
        for forbidden in (self.document["prefix"], str(self.root), "analyst note:", self.env["SIDEWORK_ARCHIL_DISK_ID"],
                          "input/request", "{{case_id}}", "fixture", "analyst.md"):
            self.assertNotIn(forbidden.encode(), saved)
        self.assertLess(len(saved), 102400)
        self.assertEqual(files, [(p.stat().st_ino, p.read_bytes()) for p in paths])
        self.assertEqual(self.advance(), final)
        self.assertCountEqual(self.log, ["producer-0", "producer-1", "verify-0", "confirm-receipt"])
        receipt.write_bytes(saved + b" ")
        damaged = read_runs(self.home, self.run_id)
        self.assertEqual((damaged["status"], damaged["graded"]), ("damaged", 0))

    def test_daily_view_shows_verified_archil_rows_without_replacing_the_filtered_receipt(self):
        from experiment_cli import command

        self.fault = "title-case"
        self.advance()
        original = self.advance()
        self.assertEqual([j["citations"] for j in original["jobs"]], [[], []])
        receipt = (self.saved / "receipt.json").read_bytes()
        trace = self.log.copy()
        explain = command(["show", self.run_id, "--explain"], self.home)
        self.assertEqual(explain["daily"]["spelling_only"], [0])  # The second total is also wrong.
        args = [self.run_id, "--rule", "refund-daily-case-v2"]
        preview = command(["preview-regrade", *args], self.home)
        linked = command(["regrade", *args, "--digest", preview["digest"]], self.home)
        self.assertEqual([j["passed"] for j in linked["jobs"]], [True, False])
        self.assertEqual(linked, command(["show", self.run_id, "--grade", preview["rule"]], self.home))
        for report in (explain, linked):
            for job in report["jobs"]:
                self.assertEqual(len(job["citations"]), 6)
                self.assertTrue(all(" · Today · " in row for row in job["citations"]))
        self.assertEqual(self.log, trace)
        self.assertEqual(command(["show", self.run_id], self.home), original)
        self.assertEqual((self.saved / "receipt.json").read_bytes(), receipt)

    def test_shutdown_during_preparation_has_no_recorded_dispatch(self):
        with patch("experiment_remote.Vault.put", side_effect=SystemExit(77)), self.assertRaises(SystemExit):
            self.advance()
        report = read_runs(self.home, self.run_id)
        self.assertEqual(report["status"], "interrupted")
        self.assertEqual(report["model_calls"], 0)
        self.assertIn("unknown", {j["state"] for j in report["jobs"]})
        self.assertIn("starting", {e["state"] for e in report["events"]})
        self.assertNotIn("unknown", {e["state"] for e in report["events"]})
        self.assertEqual(set(self.approval.read()["calls"]), {"stage"})
        self.assertFalse(self.log)

    def test_unknown_without_marker_never_replays_a_submission(self):
        self.fault = "missing"
        for _ in range(3):
            report = self.advance()
            self.assertEqual(report["status"], "interrupted")
            self.assertEqual(report["jobs"][1]["state"], "unknown")
        self.assertEqual(self.log.count("producer-1"), 1)

    def test_lost_response_reconciles_a_completed_output_after_the_deadline(self):
        self.fault = "lost"
        self.assertEqual(self.advance()["status"], "interrupted")
        self.assertEqual(self.advance()["jobs"][1]["state"], "unknown")
        with self.approval.update() as state:
            old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
            state["calls"]["producer-1"].update(submitted=old, started=old, returned=old)
        report = self.advance()
        if report["status"] == "interrupted":
            report = self.advance()
        self.assertEqual((report["graded"], report["passed"]), (2, 1))
        self.assertEqual(self.log.count("producer-1"), 1)
        self.assertTrue(self.approval.read()["calls"]["producer-1"]["reconciled"])

    def assert_terminal_failure(self, operation, crash=False, *, expired=False, restored=False):
        library = self.home / "controller.sqlite"
        if restored:
            from experiment_store import database
            with database(self.home) as db:
                original = sqlite3.connect(":memory:")
                self.addCleanup(original.close)
                db.backup(original)
        self.advance()
        before = {p: p.read_bytes() for p in self.saved.glob("job-*")}
        self.assertEqual(len(before), 2)

        def fail_check(*args):
            release, name = args[2:4]
            if name != operation:
                return self.dispatch(*args)
            self.log.append(name)
            release.intent(name)
            release.record(name, "running")
            release.record(name, "failed", exit=1, reason="failed")
            if crash:
                raise SystemExit(77)
            raise ValueError("command failed")

        with patch("experiment_remote.call", fail_check):
            if crash:
                with self.assertRaises(SystemExit):
                    self.advance()
            else:
                report = self.advance()
        calls = self.log[:]
        with patch("experiment_remote.connection", side_effect=AssertionError("Cannot dispatch again")):
            if restored:
                with closing(sqlite3.connect(":memory:")) as src, closing(sqlite3.connect(library)) as db:
                    db.backup(src)
                    original.backup(db)
                    stale = self.advance()
                    self.assertEqual(stale["status"], "interrupted")
                    self.assertFalse((self.saved / "receipt.json").exists())
                    src.backup(db)
            if crash:
                if expired:
                    with patch("experiment_release.expires", return_value=datetime.now(timezone.utc) - timedelta(hours=1)):
                        report = self.advance()
                else:
                    report = self.advance()
            self.assertEqual((report["status"], report["graded"], report["passed"]), ("incomplete", 0, 0))
            self.assertEqual(self.advance(), report)
        self.assertIn("failed", report["jobs"][0]["error"].lower())
        self.assertEqual(report["model_calls"], 2)
        self.assertTrue(all(j["state"] == "failed" and j["output_hash"] for j in report["jobs"]))
        self.assertEqual(report, json.loads((self.saved / "receipt.json").read_bytes()))
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        self.assertEqual(self.log, calls)
        self.assertEqual(calls.count(operation), 1)
        self.assertNotIn("archil_sha", report)

    def test_terminal_verifier_failure_preserves_both_answers(self):
        self.assert_terminal_failure("verify-0")

    def test_terminal_readback_failure_does_not_confirm_receipt(self):
        self.assert_terminal_failure("confirm-receipt")

    def test_crash_after_terminal_failure_does_not_repeat_verification(self):
        self.assert_terminal_failure("verify-0", crash=True)

    def test_restoring_a_pre_dispatch_queue_cannot_erase_confirmed_calls(self):
        self.assert_terminal_failure("verify-0", crash=True, restored=True)

    def test_terminal_failure_can_finish_locally_after_expiry(self):
        self.assert_terminal_failure("confirm-receipt", crash=True, expired=True)

    def test_interruption_omits_provider_error_text_and_untrusted_class_names(self):
        self.assertEqual(self.advance()["model_calls"], 2)
        error = type("UntrustedProviderException", (OSError,), {})
        with patch("experiment_remote.connection", side_effect=error("private address")):
            report = self.advance()
        reason = report["events"][-1]
        self.assertEqual((reason["slot"], reason["state"], reason["detail"]),
                         (None, "interrupted", "Check storage and access"))
        self.assertNotIn("UntrustedProviderException", json.dumps(report))
        self.assertNotIn("private address", json.dumps(report))
        self.assertEqual(report["graded"], 0)
        self.assertEqual(len(self.log), 2)

    def test_expired_grant_cannot_run_fresh_work(self):
        with patch("experiment_release.expires", return_value=datetime.now(timezone.utc) - timedelta(hours=1)), \
             patch("experiment_remote.connection") as connect:
            report = self.advance()
            self.assertEqual(report["status"], "interrupted")
            self.assertEqual(report["events"][-1]["detail"], "Reservation expired")
            connect.assert_not_called()
        self.assertEqual(self.log, [])

    def test_verifier_disagreement_cannot_be_published_as_a_match(self):
        self.fault = "fabricated"
        self.advance()
        report = self.advance()
        self.assertEqual(report["graded"], 0)
        self.assertNotIn("confirm-receipt", self.log)
        self.assertEqual(report["status"], "incomplete")
        self.assertIn("Verification failed", report["jobs"][1]["error"])
        self.assertEqual(self.advance(), report)
        self.assertEqual(self.log.count("verify-0"), 1)

    def test_wrong_confirmed_digest_keeps_both_jobs_ungraded(self):
        self.fault = "wrong-hash"
        self.advance()
        report = self.advance()
        self.assertEqual((report["status"], report["graded"]), ("incomplete", 0))
        self.assertIn("Receipt confirmation failed", report["jobs"][0]["error"])
        self.assertEqual(self.advance(), report)
        self.assertEqual(self.log.count("confirm-receipt"), 1)
        self.assertFalse((self.saved / "archil-receipt.json").exists())

    def test_cleanup_rejects_same_size_replaced_worker_outputs_even_with_stale_metadata(self):
        from experiment_disk import Vault
        self.advance()
        final = self.advance()
        self.assertEqual(final["status"], "complete")
        vault = Vault(self.disk, self.approval)
        head = self.disk.head_object
        expected = self.disk.files.copy()
        files = [k for k in expected if k.endswith(("/answer.json", "/finished.sha256"))]
        self.assertEqual(len(files), 4)
        for key in files:
            metadata = head(key)
            self.disk.files[key] = b"x" * len(expected[key])
            def stale(k):
                return metadata if k == key else head(k)
            with patch.object(self.disk, "head_object", stale), self.assertRaisesRegex(ValueError, "changed"):
                vault.clean(keep=True)
            self.assertEqual(set(self.disk.files), set(expected))
            self.disk.files[key] = expected[key]
        self.assertEqual(vault.clean(keep=True)["files"], 1)
        self.assertEqual(len(self.log), 4)

    def test_unrelated_or_changed_remote_bytes_stop_before_verification(self):
        self.advance()
        names = [k for k in self.disk.files if k.endswith("answer.json")]
        self.disk.files[names[0]], self.disk.files[names[1]] = self.disk.files[names[1]], self.disk.files[names[0]]
        report = self.advance()
        self.assertEqual(report["graded"], 0)
        self.assertFalse(any(k.startswith("verify-") for k in self.log))

    def test_duplicate_boot_identifier_cannot_establish_two_independent_workers(self):
        self.fault = "same-machine"
        self.advance()
        self.assertEqual(self.advance()["graded"], 0)
        self.assertNotIn("confirm-receipt", self.log)

    def test_malformed_output_has_coverage_and_a_fail_reason(self):
        self.fault = "bad-answer"
        self.advance()
        report = self.advance()
        self.assertEqual((report["status"], report["graded"], report["model_calls"]), ("incomplete", 1, 2))
        self.assertEqual(report["jobs"][1]["state"], "failed")
        self.assertTrue(report["jobs"][1]["error"])

    def test_cancel_after_save_cannot_launch_verification(self):
        self.advance()
        cancel(self.home, self.run_id)
        report = self.advance()
        self.assertEqual((report["status"], report["graded"], report["model_calls"]), ("canceled", 0, 2))
        self.assertEqual(len(self.log), 2)

    def test_cancel_during_upload_stops_the_next_verifier(self):
        from experiment_disk import Vault
        original = Vault.put
        self.advance()

        def stop(vault, name, data):
            original(vault, name, data)
            if name.endswith("checks.json"):
                cancel(self.home, self.run_id)

        with patch.object(Vault, "put", stop):
            self.assertEqual(self.advance()["status"], "canceled")
        self.assertCountEqual(self.log, ["producer-0", "producer-1"])

    def test_changed_verification_during_pending_save_never_releases_grades(self):
        self.advance()
        with patch("experiment_executor.save", side_effect=OSError("disk full")):
            waiting = self.advance()
        self.assertEqual((waiting["status"], waiting["graded"]), ("publishing", 0))
        path = self.saved / "archil-receipt.json"
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        bad = read_runs(self.home, self.run_id)
        self.assertEqual((bad["status"], bad["graded"], bad["passed"]), ("damaged", 0, 0))
        path.write_bytes(original)
        calls = self.log[:]
        with patch("experiment_remote.connection", side_effect=AssertionError):
            self.assertEqual(self.advance()["passed"], 1)
        self.assertEqual(self.log, calls)

    def test_crash_after_acceptance_rechecks_the_receipt_against_local_grades(self):
        from experiment_store import database
        self.advance()
        with patch("experiment_release.Release.transition", side_effect=OSError("crash")):
            self.assertEqual(self.advance()["status"], "interrupted")
        with database(self.home, create=True) as db, db:
            saved = db.execute("SELECT grade FROM experiment_jobs WHERE slot=1").fetchone()[0]
            for difference in ({"passed": True}, {"correct_cells": 2}, {"answer": {"issued": 1356}}):
                with db:
                    db.execute("UPDATE experiment_jobs SET grade=? WHERE slot=1",
                               (json.dumps({**json.loads(saved), **difference}),))
                report = self.advance()
                self.assertEqual((report["status"], report["graded"]), ("damaged", 0))
                self.assertFalse((self.saved / "receipt.json").exists())
            db.execute("UPDATE experiment_jobs SET grade=? WHERE slot=1", (saved,))
        self.assertEqual(self.advance()["passed"], 1)
        self.assertEqual(len(self.log), 4)

    def test_resume_missed_put_does_not_duplicate_an_execution(self):
        self.advance()
        put = self.disk.put_object
        for suffix in ("checks.json", "verified.json"):
            def interrupt(key, data):
                if key.endswith(suffix):
                    raise OSError("not uploaded")
                put(key, data)
            with patch.object(self.disk, "put_object", interrupt):
                self.assertEqual(self.advance()["status"], "interrupted")
        self.assertEqual(self.advance()["status"], "complete")
        self.assertCountEqual(self.log, ["producer-0", "producer-1", "verify-0", "confirm-receipt"])

    def test_old_ledger_copy_cannot_resubmit_or_clean_a_started_run(self):
        from experiment_disk import Vault
        before = self.approval.ledger.read_bytes()
        self.fault = "lost"
        self.advance()
        self.approval.ledger.write_bytes(before)
        self.fault = None
        for _ in range(2):
            self.assertEqual(self.advance()["status"], "interrupted")
        self.assertCountEqual(self.log, ["producer-0", "producer-1"])
        with self.assertRaises(ValueError):
            self.approval.ensure_stopped()
        with self.assertRaises(ValueError):
            Vault(self.disk, self.approval).clean()

    def test_lost_read_only_responses_need_per_event_reconciliation_and_count_twice(self):
        from experiment_disk import Vault
        from experiment_operator import authorize_readback
        self.advance()
        for operation in ("verify-0", "confirm-receipt"):
            def once(*args):
                name, release = args[3], args[2]
                if name == operation:
                    release.intent(name)
                    self.log.append(name)
                    release.record(name, "running")
                    release.record(name, "unknown")
                    raise Uncertain("lost reply")
                return self.dispatch(*args)
            with patch("experiment_remote.call", once):
                self.advance()
            n = len(self.log)
            self.assertEqual(self.advance()["status"], "interrupted")
            self.assertEqual(len(self.log), n)
            event = self.approval.incident(operation)
            with self.assertRaises(ValueError):
                authorize_readback(self.approval, operation, event)
            with self.approval.update() as state:
                old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
                state["calls"][operation].update(submitted=old, started=old, returned=old)
            with self.assertRaises(ValueError):
                authorize_readback(self.approval, operation, event)
            with self.assertRaises(ValueError):
                authorize_readback(self.approval, "producer-0", event)
            self.assertEqual(self.advance()["status"], "interrupted")
            self.assertEqual(len(self.log), n)
            authorize_readback(self.approval, operation, self.approval.incident(operation))
            self.assertEqual(len(self.log), n)
        report = self.advance()
        self.assertEqual((report["graded"], report["execs"], report["units"]), (2, 7, 14))
        self.assertCountEqual(self.log, ["producer-0", "producer-1", "verify-0", "verify-0-readback",
                                         "confirm-receipt", "confirm-receipt-readback"])
        self.assertEqual(self.advance(), report)
        self.assertEqual(Vault(self.disk, self.approval).clean(keep=True)["files"], 1)

    def test_unconfirmed_start_is_never_eligible_for_another_read(self):
        from experiment_operator import authorize_readback
        self.advance()
        self.approval.intent("verify-0")
        self.approval.record("verify-0", "unknown")
        with self.approval.update() as state:
            old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
            state["calls"]["verify-0"].update(submitted=old, returned=old)
        with self.assertRaises(ValueError):
            authorize_readback(self.approval, "verify-0", self.approval.incident("verify-0"))
