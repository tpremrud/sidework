"""Exercise the real queue, receipt and recovery using an isolated provider double."""
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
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
            self.assertEqual((name, paths), ("confirm-receipt", {"receipt": "receipt"}))
            response = digest(disk.files[path("receipt", "verified.json")])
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

    def test_verifier_disagreement_cannot_be_published_as_a_match(self):
        self.fault = "fabricated"
        self.advance()
        report = self.advance()
        self.assertEqual(report["graded"], 0)
        self.assertNotIn("confirm-receipt", self.log)
        self.assertNotEqual(report["status"], "complete")
        self.advance()
        self.assertEqual(self.log.count("verify-0"), 1)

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
