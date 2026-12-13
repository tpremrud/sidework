"""Run the same experiment commands Projects uses against disposable files."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
import unittest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples/experiments"


class ExperimentTest(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.folder = self.root / "two saved answers"
        shutil.copytree(EXAMPLES, self.folder, ignore=shutil.ignore_patterns("results"))
        self.path = self.folder / "sidework-experiment.yaml.example"
        self.inputs = self.folder / "refunds.jsonl"
        self.library = self.root / "library"
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.root), SIDEWORK_DATA_DIR=str(self.library))

    def command(self, *args, error=None):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "runtime/sidework.py"), "experiment", *args],
                           cwd=self.root, env=self.env, capture_output=True, text=True, timeout=15)
        if error:
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("do-not-print", p.stderr + p.stdout)
            self.assertIn(error, json.loads(p.stderr)["error"])
            return
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_preview_is_read_only_and_pins_the_selected_pair(self):
        preview = self.command("preview", self.path)
        self.assertEqual((preview["jobs"], preview["model_calls"], preview["cost_usd"]), (2, 0, "0.00"))
        self.assertEqual(preview["reads"], [str(self.path), str(self.inputs)])
        self.assertEqual(preview["results"], str(self.folder / "results"))
        self.assertEqual(preview["case_ids"], ["2024-06-12"])
        self.assertTrue(preview["sources"][0]["url"].endswith("/DailyTreasuryStatement_20240612.pdf"))
        self.assertIn("Tables II and V", preview["sources"][0]["label"])
        self.assertEqual(preview["digest"], self.command("preview", self.path)["digest"])
        self.assertFalse((self.folder / "results").exists())
        self.assertFalse(self.library.exists())

    def test_invalid_inputs_cannot_select_code_or_hide_a_cost(self):
        original = self.path.read_text()
        for old, new, message in [
            ("version: 1", "version: 1\nversion: 2", "YAML"),
            ("version: 1", "version: 1\n---\nversion: 2", "YAML"),
            ("version: 1", "version: !!int 1", "YAML"),
            ("version: 1", "version: &v 1\nalias: *v", "YAML"),
            ("version: 1", "version: 1\nshell: $(do-not-print)", "fields"),
            ("version: 1", "version: 1\napi_key: do-not-print", "fields"),
            ("Recheck the two June answers", "sk-proj-do-not-print", "credential"),
            ("cases: 1", "cases: true", "cases"),
            ("cases: 1", "cases: 2", "Dataset count"),
            ("./refunds.jsonl", "../outside.jsonl", "relative path"),
            ("./refunds.jsonl", "https://example.org/test.jsonl", "relative path"),
            ("path: ./refunds.jsonl", "disk: demo\n  path: ./refunds.jsonl", "dataset"),
            ("./results", "./.git/config", "relative path"),
            ("max_jobs: 2", "max_jobs: 1", "exceeds"),
            ("max_parallel: 2", "max_parallel: 5", "max_parallel"),
            ('"0.00"', '"1.00"', "0.00"),
            ("score-saved-v1", "python", "runner"),
            ("refund-numbers-v1", "missing", "grader"),
            ("with-note", "documents", "distinct"),
            ("version: 1", "version: " + "[" * 15 + "1" + "]" * 15, "YAML"),
            ("version: 1", "# " + "x" * 16400, "bytes"),
        ]:
            with self.subTest(replacement=new[:25]):
                text = original.replace(old, new)
                if new == "cases: 2":
                    text = text.replace("max_jobs: 2", "max_jobs: 4")
                self.path.write_text(text)
                self.command("preview", self.path, error=message)
        self.assertFalse(self.library.exists())
        self.assertFalse((self.folder / "results").exists())

    def test_cannot_follow_links_or_inconsistent_case_data(self):
        original = self.inputs.read_text()
        for value, message in [
            (original.replace("224", "225", 1), "disagree"),
            (original.replace("224", "true"), "amounts"),
            (original.replace("224", '224, "business_eft": 1', 1), "duplicate"),
            (original.replace('"issued":1396', '"issued":1.5'), "amounts"),
            (original.replace("2024-06-12", r"\u001bdo-not-print"), "case ID"),
        ]:
            self.inputs.write_text(value)
            self.command("preview", self.path, error=message)
        self.inputs.write_text(original)
        (self.folder / "results").symlink_to(self.root)
        self.command("preview", self.path, error="without links")
        (self.folder / "results").unlink()
        outside = self.inputs.rename(self.root / "unselected.jsonl")
        self.inputs.symlink_to(outside)
        self.command("preview", self.path, error="input file")
        self.assertFalse(self.library.exists())

    def confirm(self, preview=None, key=None, *options, error=None):
        preview = preview or self.command("preview", self.path)
        return self.command("confirm", self.path, "--digest", preview["digest"],
                            "--key", key or uuid4().hex, *options, error=error)

    def wait_for_run(self, run_id):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            run = self.command("show", run_id)
            if run["finished_at"]:
                return run
            time.sleep(0.02)
        self.fail(run)

    def test_two_wrong_answers_can_finish_and_reopen(self):
        request = self.confirm()
        run = self.wait_for_run(request["id"])
        self.assertEqual(run["status"], "complete")
        self.assertEqual((run["graded"], run["passed"], run["total"]), (2, 0, 2))
        self.assertEqual(run["manifest"]["provenance"], "Numeric replay")
        self.assertEqual([j["answer"] for j in run["jobs"]], [
            {"eft": 1330, "checks": 66, "issued": 1396},
            {"eft": 1300, "checks": 66, "issued": 1366},
        ])
        self.assertEqual(run["jobs"][0]["reference"], {"eft": 1290, "checks": 66, "issued": 1356})
        self.assertEqual(run["model_calls"], 0)
        self.assertLessEqual(run["submitted_at"], run["started_at"])
        self.assertLessEqual(run["started_at"], run["finished_at"])
        self.assertTrue(1 <= run["peak"] <= 2)
        receipt = self.folder / "results" / run["id"] / "receipt.json"
        self.assertEqual(json.loads(receipt.read_text())["id"], run["id"])
        self.inputs.unlink()
        self.path.unlink()
        self.assertEqual(self.command("show", run["id"]), run)
        self.assertEqual(self.command("list")[0]["id"], run["id"])

    def test_earlier_pair_remains_a_separate_recording(self):
        self.path = self.folder / "earlier" / self.path.name
        run = self.wait_for_run(self.confirm()["id"])
        self.assertEqual(run["manifest"]["provenance"], "Recorded answers")
        self.assertEqual([j["answer"]["issued"] for j in run["jobs"]], [82265, 3260])
        self.assertEqual((run["model_calls"], run["graded"], run["passed"]), (0, 2, 0))

    def test_malformed_and_missing_files_after_preview_require_refresh(self):
        preview = self.command("preview", self.path)
        self.inputs.write_bytes(self.inputs.read_bytes() + b"\n")
        self.confirm(preview, error="Inputs changed")
        self.inputs.unlink()
        self.confirm(preview, error="Inputs changed")
        self.path.unlink()
        self.confirm(preview, error="Inputs changed")
        self.assertFalse(self.library.exists())

    def test_recheck_after_edit_and_rerun_on_exact_new_bytes(self):
        preview = self.command("preview", self.path)
        case = json.loads(self.inputs.read_text())
        case["saved_answers"]["documents"]["issued"] = 1356
        case["saved_answers"]["with-note"] = dict(eft=1290, checks=66, issued=1356)
        self.inputs.write_text(json.dumps(case))
        self.confirm(preview, error="Inputs changed")
        self.assertFalse(self.library.exists())
        first = self.wait_for_run(self.confirm()["id"])
        self.assertEqual((first["passed"], first["graded"]), (1, 2))
        self.assertFalse(first["jobs"][0]["passed"])
        second = self.wait_for_run(self.confirm()["id"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.command("show", first["id"]), first)
        self.assertEqual(len(list((self.folder / "results").iterdir())), 2)

    def test_concurrent_confirmation_creates_one_run_and_one_attempt_each(self):
        preview, key = self.command("preview", self.path), uuid4().hex
        with ThreadPoolExecutor(2) as pool:
            requests = list(pool.map(lambda _: self.confirm(preview, key), range(2)))
        self.assertEqual(requests[0]["id"], requests[1]["id"])
        self.assertEqual(sorted(r["created"] for r in requests), [False, True])
        run = self.wait_for_run(requests[0]["id"])
        self.assertEqual(len(self.command("list")), 1)
        self.assertEqual([job["attempt"] for job in run["jobs"]], [1, 1])
        self.assertEqual([event["state"] for event in run["events"]].count("started"), 1)
        self.command("work", run["id"])
        self.assertEqual(self.command("show", run["id"]), run)

    def test_damage_clears_the_verdict_in_history_and_detail(self):
        run = self.wait_for_run(self.confirm()["id"])
        folder = self.folder / "results" / run["id"]
        for path in [folder / "job-1-attempt-1.json", folder / "receipt.json"]:
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            self.assertEqual(self.command("list")[0]["status"], "damaged")
            damaged = self.command("show", run["id"])
            self.assertEqual(damaged["graded"], 0)
            self.assertNotIn("passed", damaged["jobs"][0])
            path.unlink()
            self.assertEqual(self.command("show", run["id"])["status"], "damaged")
            path.write_bytes(saved)
            self.assertEqual(self.command("show", run["id"]), run)

    def test_replaced_results_folder_cannot_redirect_writes(self):
        receipt = self.confirm(None, None, "--queue-only")
        (self.folder / "results").symlink_to(self.root)
        self.command("work", receipt["id"])
        run = self.command("show", receipt["id"])
        self.assertEqual(run["status"], "failed")
        self.assertFalse((self.root / run["id"]).exists())
        self.assertEqual(run["graded"], 0)

    def test_cancel_queued_work_only_changes_the_selected_run(self):
        first = self.confirm(None, None, "--queue-only")["id"]
        second = self.confirm(None, None, "--queue-only")["id"]
        self.command("cancel", first)
        stopped = self.wait_for_run(first)
        self.assertEqual(stopped["status"], "canceled")
        self.assertEqual([j["attempt"] for j in stopped["jobs"]], [0, 0])
        self.assertEqual(self.command("show", second)["status"], "queued")
        self.command("resume", second)
        self.assertEqual(self.wait_for_run(second)["graded"], 2)

    def test_other_tasks_use_the_same_preview_and_receipt(self):
        for filename, field, expected, passed in [
            ("customs.yml", "gross_today", 124, 4), ("words.yaml", "words", 6, 1),
        ]:
            with self.subTest(task=filename):
                self.path = self.folder / filename
                run = self.wait_for_run(self.confirm()["id"])
                self.assertEqual(run["passed"], passed)
                self.assertEqual(run["jobs"][0]["reference"][field], expected)
                self.assertIn("scope", run["manifest"]["display"])
                self.assertTrue(run["jobs"][0]["evidence"])
                self.assertEqual(self.command("show", run["id"]), run)

    def corrupt(self, sql, *values):
        db = sqlite3.connect(self.library / "runtime/controller.sqlite")
        with db:
            db.execute(sql, values)
        db.close()

    def test_history_quarantines_changed_grades_and_missing_events(self):
        first = self.wait_for_run(self.confirm()["id"])
        second = self.wait_for_run(self.confirm()["id"])
        self.corrupt("UPDATE experiment_jobs SET grade=replace(grade,'false','true') WHERE run=? AND slot=0",
                     first["id"])
        self.assertEqual(self.command("show", first["id"])["status"], "damaged")
        self.assertEqual(self.command("list")[1]["passed"], 0)
        self.corrupt("DELETE FROM experiment_events WHERE run=?", first["id"])
        self.assertEqual([r["status"] for r in self.command("list")], ["complete", "damaged"])
        self.assertEqual(self.command("show", second["id"]), second)

    def test_missing_job_or_changed_snapshot_blocks_execution(self):
        for sql in ("DELETE FROM experiment_jobs WHERE run=? AND slot=1",
                    "UPDATE experiments SET cases=replace(cases,'1396','1356') WHERE id=?"):
            run = self.confirm(None, None, "--queue-only")["id"]
            self.corrupt(sql, run)
            self.command("work", run, error="damaged")
            self.assertEqual(self.command("show", run)["status"], "damaged")
            self.assertFalse((self.folder / "results" / run).exists())

    def interrupt_publication(self, before_intent=False, filename=None):
        from experiment_executor import work
        from experiment_store import save
        from unittest.mock import patch
        if filename:
            self.path = self.folder / filename
        run = self.confirm(None, None, "--queue-only")["id"]

        def no_receipt(manifest, ident, name, data):
            if name == "receipt.json":
                raise OSError("disk full")
            return save(manifest, ident, name, data)

        if before_intent:
            with patch("experiment_executor.finish", side_effect=SystemExit), self.assertRaises(SystemExit):
                work(self.library / "runtime", run)
        else:
            with patch("experiment_executor.save", no_receipt):
                work(self.library / "runtime", run)
        self.assertFalse((self.folder / "results" / run / "receipt.json").exists())
        return run

    def test_missing_receipt_write_withholds_all_verdicts_and_resumes_once(self):
        run = self.interrupt_publication(filename="customs.yml")
        folder = self.folder / "results" / run
        files = {p: (p.stat().st_ino, p.read_bytes()) for p in folder.glob("job-*")}
        self.assertEqual(len(files), 4)
        for info in (self.command("show", run), self.command("list")[0]):
            self.assertEqual((info["status"], info["graded"], info["passed"]), ("publishing", 0, 0))
            self.assertIsNone(info["finished_at"])
        for job in self.command("show", run)["jobs"]:
            self.assertEqual(job["state"], "saved")
            self.assertTrue({"grade", "passed", "reference", "answer"}.isdisjoint(job))
        self.command("work", run)
        result = self.command("show", run)
        self.assertEqual(result, json.loads((folder / "receipt.json").read_bytes()))
        self.assertEqual((result["status"], result["passed"]), ("complete", 4))
        self.assertEqual(sum(e["state"] == "started" for e in result["events"]), 1)
        self.assertEqual(files, {p: (p.stat().st_ino, p.read_bytes()) for p in files})

    def test_interrupt_before_commit_hides_unconfirmed_matches(self):
        run = self.interrupt_publication(before_intent=True, filename="customs.yml")
        for result in (self.command("show", run), self.command("list")[0]):
            self.assertEqual((result["status"], result["graded"], result["passed"]), ("interrupted", 0, 0))
        for job in self.command("show", run)["jobs"]:
            self.assertEqual(job["state"], "saved")
            self.assertTrue({"grade", "passed", "reference", "answer"}.isdisjoint(job))
        self.command("work", run)
        self.assertEqual(self.command("show", run)["passed"], 4)

    def test_pending_save_detects_changed_job_and_peak(self):
        run = self.interrupt_publication()
        job = self.folder / "results" / run / "job-1-attempt-1.json"
        saved = job.read_bytes()
        job.unlink()
        self.assertEqual(self.command("show", run)["status"], "damaged")
        job.write_bytes(saved)
        self.assertEqual(self.command("show", run)["status"], "publishing")
        self.corrupt("UPDATE experiments SET peak=peak+1 WHERE id=?", run)
        self.assertEqual(self.command("list")[0]["status"], "damaged")
        self.command("work", run, error="Pending receipt changed")
        self.assertFalse((job.parent / "receipt.json").exists())

    def test_grade_drift_before_publication_cannot_be_self_signed(self):
        run = self.interrupt_publication(before_intent=True)
        folder = self.folder / "results" / run
        self.corrupt("UPDATE experiment_jobs SET grade=replace(grade,'false','true') WHERE run=? AND slot=0", run)
        self.command("work", run)
        self.assertFalse((folder / "receipt.json").exists())
        self.assertEqual(self.command("show", run)["status"], "damaged")
        self.corrupt("UPDATE experiment_jobs SET grade=replace(grade,'true','false') WHERE run=? AND slot=0", run)
        self.command("work", run)
        self.assertEqual(self.command("show", run)["status"], "complete")

    def test_restart_after_receipt_rename_recovers_the_exact_saved_receipt(self):
        run = self.confirm(None, None, "--queue-only")["id"]
        interrupt = """
import os, sys
sys.path.insert(0, sys.argv[1])
from experiment_executor import work
from sidework import home_path
def crash(frame, event, arg):
    if event == "return" and frame.f_code.co_name == "save" and frame.f_locals.get("name") == "receipt.json":
        os._exit(77)
    return crash
sys.settrace(crash)
work(home_path(), sys.argv[2])
"""
        p = subprocess.run([sys.executable, "-B", "-c", interrupt, str(ROOT / "runtime"), run],
                           env=self.env, timeout=15)
        self.assertEqual(p.returncode, 77)
        path = self.folder / "results" / run / "receipt.json"
        receipt = path.read_bytes()
        inode = path.stat().st_ino
        waiting = self.command("show", run)
        self.assertEqual((waiting["status"], waiting["graded"]), ("publishing", 0))
        path.write_bytes(receipt + b" ")
        self.assertEqual(self.command("show", run)["status"], "damaged")
        path.write_bytes(receipt)
        from experiment_executor import work
        from unittest.mock import patch
        with patch("experiment_executor.save", side_effect=AssertionError("Cannot write again")):
            work(self.library / "runtime", run)
        self.assertEqual(path.stat().st_ino, inode)
        reopened = self.command("show", run)
        self.assertEqual(reopened["status"], "complete")
        self.assertEqual(reopened, json.loads(receipt))
        self.assertEqual([job["attempt"] for job in reopened["jobs"]], [1, 1])

    def test_interrupted_saved_answer_is_not_advertised_as_running(self):
        run = self.confirm(None, None, "--queue-only")["id"]
        interrupt = """
import os, sys, threading
sys.path.insert(0, sys.argv[1])
from experiment_executor import work
from sidework import home_path
def crash(frame, event, arg):
    if event == "return" and frame.f_code.co_name == "move" and frame.f_locals.get("state") == "saved":
        os._exit(77)
    return crash
threading.settrace(crash)
work(home_path(), sys.argv[2])
"""
        p = subprocess.run([sys.executable, "-B", "-c", interrupt, str(ROOT / "runtime"), run],
                           env=self.env, timeout=15)
        self.assertEqual(p.returncode, 77)
        stopped = self.command("show", run)
        self.assertEqual(stopped["status"], "interrupted")
        self.assertNotIn("running", [j["state"] for j in stopped["jobs"]])
        self.assertEqual(self.command("list")[0]["status"], "interrupted")
        originals = {f: (f.stat().st_ino, f.read_bytes()) for f in
                     (self.folder / "results" / run).glob("job-*.json")}
        self.assertTrue(originals)
        self.command("work", run)
        resumed = self.command("show", run)
        self.assertEqual(resumed["status"], "complete")
        self.assertIn("recovering", [e["state"] for e in resumed["events"]])
        self.assertEqual([j["attempt"] for j in resumed["jobs"]], [1, 1])
        self.assertTrue(all((p.stat().st_ino, p.read_bytes()) == original for p, original in originals.items()))

    def test_unknown_user_path_is_a_safe_error(self):
        self.command("preview", "~sidework-no-user-012345/x.yaml", error="folder")

    def test_an_edited_statement_cannot_borrow_the_recorded_label(self):
        self.assertEqual(self.command("preview", self.path)["provenance"], "Numeric replay")
        case = json.loads(self.inputs.read_text())
        for table in ("table_II", "table_V"):
            case[table].update(business_eft=0, individual_eft=1300)
        case["table_V"].update(business_checks=0, individual_checks=66)
        self.inputs.write_text(json.dumps(case))
        run = self.wait_for_run(self.confirm()["id"])
        self.assertEqual(run["passed"], 1)
        self.assertEqual(run["manifest"]["provenance"], "Custom data")
        self.assertFalse(run["manifest"].get("sources"))

    def test_cancel_after_interrupted_start_never_creates_a_new_answer(self):
        run = self.confirm(None, None, "--queue-only")["id"]
        self.corrupt("UPDATE experiment_jobs SET state='starting',attempt=1 WHERE run=? AND slot=0", run)
        self.command("cancel", run)
        report = self.wait_for_run(run)
        self.assertEqual([j["state"] for j in report["jobs"]], ["canceled", "canceled"])
        self.assertFalse(list((self.folder / "results" / run).glob("job-*.json")))

    def test_an_empty_id_never_opens_or_acts_on_history(self):
        for action in ("show", "cancel", "resume"):
            self.command(action, "", error="Unknown experiment")
