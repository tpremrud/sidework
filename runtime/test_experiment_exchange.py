"""Public exchange commands with an empty library and an agent that never sees the answer key."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


class Exchange(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = {"HOME": str(self.root), "SIDEWORK_DATA_DIR": str(self.root / "private"),
                    "PATH": os.environ["PATH"]}
        self.folder = self.root / "agent tasks"
        shutil.copytree(ROOT / "examples/experiments", self.folder, ignore=shutil.ignore_patterns("results"))
        self.path = self.folder / "sidework-experiment.yaml.example"
        self.answers = self.root / "new answers.json"

    def cli(self, *args, error=None):
        process = subprocess.run([sys.executable, "-B", str(ROOT / "runtime/sidework.py"), "experiment", *args],
                                 env=self.env, cwd=self.root, timeout=15, capture_output=True, text=True)
        self.assertNotIn("do-not-print", process.stdout + process.stderr)
        if error:
            self.assertNotEqual(process.returncode, 0)
            self.assertIn(error, json.loads(process.stderr)["error"])
            return
        self.assertEqual(process.returncode, 0, process.stderr)
        return json.loads(process.stdout)

    def export(self):
        plan = self.cli("preview", self.path)
        self.request = ("export", self.path, "--digest", plan["digest"], "--key", uuid4().hex)
        self.ticket = self.cli(*self.request)
        self.exported = Path(self.ticket["path"])
        self.task = json.loads(self.exported.read_bytes())

    def test_export_is_an_inert_assignment_with_no_answers_or_private_paths(self):
        self.export()
        raw = self.exported.read_bytes()
        self.assertEqual(self.task["version"], "sidework.task/1")
        self.assertEqual(self.task["run"], self.ticket["id"])
        self.assertEqual(hashlib.sha256(raw).hexdigest(), self.ticket["task_sha256"])
        self.assertEqual(self.task["case_ids"], ["2024-06-12"])
        self.assertEqual(self.task["variants"], ["documents", "with-note"])
        self.assertEqual([r["variant"] for r in self.task["items"]], self.task["variants"])
        self.assertNotIn("note", self.task["items"][0]["input"].lower())
        self.assertIn("analyst note", self.task["items"][1]["input"].lower())
        self.assertEqual(self.task["items"][0]["data"]["table_II"]["business_eft"], 224)
        for marker in [str(self.root), "grader", "saved_answers", "1396", "1366", "1356", "https://",
                       "OPENAI_API_KEY", "command", "reference", "results/"]:
            self.assertNotIn(marker, json.dumps(self.task["items"][0]["data"]) if marker.isdigit()
                             else raw.decode())
        self.assertEqual(self.exported.stat().st_mode & 0o777, 0o600)
        before = self.exported.stat().st_ino
        self.assertEqual(self.cli(*self.request), self.ticket)
        self.assertEqual(self.exported.stat().st_ino, before)
        self.assertEqual(self.cli("list"), [])
        self.assertFalse(list(self.folder.rglob("receipt.json")))

    def test_export_rejects_a_changed_source_or_existing_different_task(self):
        self.export()
        raw = self.exported.read_bytes()
        self.exported.write_bytes(raw + b" ")
        self.cli(*self.request, error="differ")
        self.assertEqual(self.exported.read_bytes(), raw + b" ")
        self.path.write_text(self.path.read_text() + "\n")
        self.cli(*self.request, error="Inputs changed")

    def returned(self):
        records = []
        for row in self.task["items"]:
            records.append({"id": row["id"], "input_sha256": row["input_sha256"], "status": "answered",
                            "started_at": "2026-12-13T00:00:00Z", "finished_at": "2026-12-13T00:00:02Z",
                            "output": {"eft": 1290, "checks": 66, "issued": 1356}})
        return {"version": "sidework.answers/1", "run": self.task["run"], "producer": "bounded-agent",
                "task_sha256": self.ticket["task_sha256"], "answers": records}

    def review(self, reply, error=None):
        self.answers.write_text(json.dumps(reply))
        return self.cli("preview-import", self.path, self.answers, error=error)

    def submit(self, preview, error=None):
        self.import_request = ("import", self.path, self.answers, "--digest", preview["digest"],
                               "--key", uuid4().hex)
        return self.cli(*self.import_request, error=error)

    def finished(self, run):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            result = self.cli("show", run)
            if result["finished_at"]:
                return result
            time.sleep(0.04)
        self.fail("No final receipt")

    def test_import_grades_in_assignment_order_and_reopens_without_agent(self):
        self.export()
        reply = self.returned()
        reply["answers"][1]["output"]["eft"] = 0
        reply["answers"][1]["usage"] = {"input_tokens": 5, "output_tokens": 6, "cost_microusd": 7}
        reply["answers"].reverse()
        preview = self.review(reply)
        self.assertEqual(preview["provenance"], "User-supplied")
        self.assertEqual((preview["received"], preview["jobs"], preview["model_calls"]), (2, 2, 0))
        self.assertEqual(self.cli("list"), [])
        request = self.submit(preview)
        self.assertEqual(request["id"], self.ticket["id"])
        run = self.finished(request["id"])
        self.assertEqual((run["status"], run["graded"], run["passed"], run["model_calls"]),
                         ("complete", 2, 1, 0))
        self.assertEqual([job["variant"] for job in run["jobs"]], ["documents", "with-note"])
        self.assertEqual([job["passed"] for job in run["jobs"]], [True, False])
        self.assertEqual(run["jobs"][0]["reference"], {"eft": 1290, "checks": 66, "issued": 1356})
        self.assertIsNone(run["jobs"][0]["record"]["usage"])
        self.assertEqual(run["jobs"][1]["record"]["usage"]["cost_microusd"], 7)
        self.assertFalse(self.cli(*self.import_request)["created"])
        self.submit(preview, error="already")
        self.path.unlink()
        self.answers.unlink()
        self.assertEqual(self.cli("show", run["id"]), run)
        self.assertEqual(len(self.cli("list")), 1)
        self.assertNotIn("saved_answers", run["cases"][0])

    def test_import_rejects_duplicates_stale_slots_and_foreign_fields_before_writing(self):
        self.export()
        for change, reason in [
            (lambda b: b.update(version=True), "version"),
            (lambda b: b.update(producer="sk-proj-do-not-print"), "credentials"),
            (lambda b: b.update(run="1" * 32), "Unknown"),
            (lambda b: b.update(task_sha256="1" * 64), "hash"),
            (lambda b: b.update(command="do-not-print"), "fields"),
            (lambda b: b["answers"].append(b["answers"][0]), "Duplicate"),
            (lambda b: b["answers"][0].update(id="job-3"), "Unknown"),
            (lambda b: b["answers"][0].update(input_sha256=b["answers"][1]["input_sha256"]), "another input"),
            (lambda b: b["answers"][0].update(finished_at="2020-01-01T00:00:00Z"), "times"),
            (lambda b: b["answers"][0].update(usage={"cost_microusd": True}), "usage"),
            (lambda b: b["answers"][0].update(status="launch"), "status"),
            (lambda b: b["answers"][0].update(status="uncertain"), "null"),
            (lambda b: b["answers"][0]["output"].update(issued=True), "whole number"),
            (lambda b: b["answers"][0]["output"].update(passed=True), "fields"),
        ]:
            with self.subTest(reason=reason):
                data = self.returned()
                change(data)
                self.review(data, error=reason)
        self.answers.write_text('{"run":"first","run":"second"}')
        self.cli("preview-import", self.path, self.answers, error="duplicate")
        self.answers.write_bytes(b" " * 262145)
        self.cli("preview-import", self.path, self.answers, error="bytes")
        self.answers.unlink()
        self.answers.symlink_to(self.exported)
        self.cli("preview-import", self.path, self.answers, error="Links")
        self.assertEqual(self.cli("list"), [])
        self.assertEqual([p.name for p in self.exported.parent.iterdir()], ["task.json"])

    def test_changed_file_after_review_withholds_the_submission(self):
        self.export()
        preview = self.review(self.returned())
        self.answers.write_bytes(self.answers.read_bytes() + b"\n")
        self.submit(preview, error="Inputs changed")
        self.answers.write_text(json.dumps(self.returned()))
        task = self.exported.read_bytes()
        self.exported.write_bytes(task + b"\n")
        self.submit(preview, error="Restore")
        self.exported.write_bytes(task)
        self.path.write_bytes(self.path.read_bytes() + b"\n")
        self.submit(preview, error="changed inputs")
        self.assertEqual(self.cli("list"), [])

    def test_reserved_files_block_return_before_review_and_after_preview_without_consuming_it(self):
        from experiment_exchange import review
        from experiment_store import submit
        self.export()
        folder = self.exported.parent
        reply = self.returned()
        preview = self.review(reply)
        home = self.root / "private/runtime"
        manifest, cases, raw = review(home, self.path, str(self.answers))
        for name in ("receipt.json", "job-1-attempt-1.json", "RECEIVED.json", "grade-refund-issued-v1.json",
                     ".pending-return", "JOB-2-ATTEMPT-1.JSON"):
            with self.subTest(name=name):
                conflict = folder / name
                conflict.write_bytes(raw)
                selected = conflict if conflict.suffix == ".json" else self.answers
                self.cli("preview-import", self.path, selected, error="reserved")
                self.submit(preview, error="reserved")
                with self.assertRaisesRegex(ValueError, "reserved"):
                    submit(home, manifest, cases, uuid4().hex, returned=raw)
                self.assertEqual(self.cli("list"), [])
                self.assertEqual(conflict.read_bytes(), raw)
                conflict.unlink()
        link = folder / "receipt.json"
        link.symlink_to(self.root / "missing")
        self.review(reply, error="reserved")
        self.assertTrue(link.is_symlink())
        link.unlink()
        self.assertEqual(list(folder.iterdir()), [self.exported])
        (folder / "notes.txt").write_text("keep")
        result = self.finished(self.submit(preview)["id"])
        self.assertEqual((result["graded"], result["passed"]), (2, 2))
        self.assertEqual((folder / "notes.txt").read_text(), "keep")

    def test_example_agent_rejects_reserved_filenames_in_the_task_directory(self):
        self.export()
        for name in ("receipt.json", "JOB-1-attempt-1.json", "received.json", "grade-refund-issued-v1.json"):
            output = self.exported.with_name(name)
            process = subprocess.run([sys.executable, "-IB", self.folder / "answer.py", self.exported, output],
                                     env=self.env, capture_output=True, timeout=3)
            self.assertNotEqual(process.returncode, 0)
            self.assertIn(b"separate folder", process.stderr)
            self.assertFalse(output.exists())

    def test_partial_returns_do_not_count_as_wrong_and_damage_clears_all_grades(self):
        self.export()
        returned = self.returned()
        returned["answers"].pop()
        preview = self.review(returned)
        self.assertEqual((preview["received"], preview["available"]), (1, 1))
        run = self.finished(self.submit(preview)["id"])
        self.assertEqual((run["status"], run["passed"], run["graded"]), ("incomplete", 1, 1))
        self.assertEqual(run["jobs"][1]["record"]["status"], "missing")
        for name in ("task.json", "received.json", "job-1-attempt-1.json", "job-2-attempt-1.json"):
            path = self.exported.parent / name
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            damaged = self.cli("show", run["id"])
            self.assertEqual((damaged["status"], damaged["graded"], damaged["passed"]), ("damaged", 0, 0))
            self.assertTrue(all("answer" not in j for j in damaged["jobs"]))
            self.assertTrue(all("returns" not in case for case in damaged["cases"]))
            path.write_bytes(original)
            self.assertEqual(self.cli("show", run["id"]), run)

    def test_standalone_program_on_two_independent_task_shapes_and_paired_profiles(self):
        for file in ("sidework-experiment.yaml.example", "words.yaml", "customs.yml",
                     "refunds-luna.yaml", "refunds-archil.yaml"):
            with self.subTest(file=file):
                self.path = self.folder / file
                self.export()
                agent = self.root / ("isolated agent " + file)
                agent.mkdir()
                shutil.copyfile(self.exported, agent / "task.json")
                shutil.copyfile(self.folder / "answer.py", agent / "answer.py")
                subprocess.run([sys.executable, "-I", "-B", "answer.py", "task.json", "my answers.json"],
                               env={"HOME": str(agent)}, check=True, cwd=agent, timeout=5)
                self.answers = agent / "my answers.json"
                preview = self.cli("preview-import", self.path, self.answers)
                run = self.finished(self.submit(preview)["id"])
                self.assertEqual(run["passed"], self.ticket["jobs"])
                self.assertEqual((run["model_calls"], run["backend"]), (0, "local"))
                self.assertNotIn("inference", run["manifest"])
                if "rows" in run["cases"][0]:
                    self.assertEqual(run["jobs"][1]["correct_cells"], 6)
                    self.assertEqual(run["jobs"][1]["answer"]["issued"], 1356)

    def test_a_hard_stop_during_return_publication_preserves_one_recoverable_confirmation(self):
        import sqlite3
        from contextlib import closing
        for edge in ("before", "after"):
            with self.subTest(edge=edge):
                self.export()
                preview = self.review(self.returned())
                action = ["import", self.path, self.answers, "--digest", preview["digest"], "--key", uuid4().hex]
                code = ("import sys;sys.path.insert(0,sys.argv[1]);"
                        "from test_experiment_exchange import stop_import;stop_import(*sys.argv[2:])")
                child = subprocess.run([sys.executable, "-IB", "-c", code, ROOT / "runtime", edge, *action],
                                       env=self.env, capture_output=True, timeout=8)
                self.assertEqual((child.returncode, child.stderr), (73, b""))
                run = self.ticket["id"]
                raw = self.answers.read_bytes()
                destination = self.exported.with_name("received.json")
                self.assertEqual(destination.exists(), edge == "after")
                if destination.exists():
                    inode = destination.stat().st_ino
                    self.assertEqual(destination.read_bytes(), raw)
                self.assertEqual(self.cli("list")[0]["id"], run)
                self.assertEqual(self.cli("show", run)["status"], "queued")
                self.assertEqual(self.cli(*action), {"id": run, "created": False})
                self.submit(preview, error="already")
                self.answers.unlink()
                with closing(sqlite3.connect(self.root / "private/runtime/controller.sqlite")) as db, db:
                    db.execute("UPDATE experiment_pending_returns SET payload=? WHERE run=?", (raw + b" ", run))
                    db.commit()
                    self.assertEqual(self.cli("show", run)["status"], "damaged")
                    self.cli("resume", run, error="Restore")
                    db.execute("UPDATE experiment_pending_returns SET payload=? WHERE run=?", (raw, run))
                self.assertEqual(self.cli("show", run)["status"], "queued")
                for name in ("job-1-attempt-1.json", "receipt.json", "grade-refund-issued-v1.json"):
                    collision = destination.with_name(name)
                    collision.write_bytes(b"unrelated")
                    self.cli("work", run)
                    blocked = self.cli("show", run)
                    self.assertEqual((blocked["status"], blocked["graded"]), ("damaged", 0))
                    self.assertTrue(all(job["attempt"] == 0 for job in blocked["jobs"]))
                    self.assertEqual(collision.read_bytes(), b"unrelated")
                    self.assertEqual(destination.exists(), edge == "after")
                    collision.unlink()
                    self.assertEqual(self.cli("show", run)["status"], "queued")
                if edge == "before":
                    destination.write_bytes(raw + b" ")
                    self.assertEqual(self.cli("show", run)["status"], "damaged")
                    self.cli("resume", run, error="Restore")
                    self.assertEqual(destination.read_bytes(), raw + b" ")
                    destination.unlink()
                self.cli("resume", run)
                final = self.finished(run)
                self.assertEqual((final["passed"], final["model_calls"]), (2, 0))
                self.assertEqual(destination.read_bytes(), raw)
                if edge == "after":
                    self.assertEqual(destination.stat().st_ino, inode)
                with closing(sqlite3.connect(self.root / "private/runtime/controller.sqlite")) as db, db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM experiment_pending_returns").fetchone()[0], 0)
                destination.unlink()
                self.assertEqual(self.cli("show", run)["status"], "damaged")
                destination.write_bytes(raw)
                self.assertEqual(self.cli("show", run), final)

    def test_changes_while_waiting_for_the_library_lock_refuse_an_import(self):
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import contextmanager
        from threading import Event
        from unittest.mock import patch
        from experiment_exchange import review
        from experiment_store import database, submit
        self.export()
        self.review(self.returned())
        home = self.root / "private/runtime"
        manifest, cases, raw = review(home, self.path, str(self.answers))
        waiting = Event()

        @contextmanager
        def observe(*args, **kwargs):
            with database(*args, **kwargs) as db:
                db.set_trace_callback(lambda sql: waiting.set() if sql == "BEGIN IMMEDIATE" else None)
                yield db

        for path in (self.answers, self.path, self.folder / "refunds.jsonl", self.exported):
            with self.subTest(filename=path.name), ThreadPoolExecutor(max_workers=1) as pool, \
                    database(home, create=True) as other, patch("experiment_store.database", observe):
                before = path.read_bytes()
                waiting.clear()
                other.execute("BEGIN IMMEDIATE")
                try:
                    request = pool.submit(submit, home, manifest, cases, uuid4().hex, returned=raw)
                    self.assertTrue(waiting.wait(2))
                    self.assertFalse(request.done())
                    path.write_bytes(before + b" ")
                finally:
                    other.commit()
                with self.assertRaisesRegex(ValueError, "changed"):
                    request.result(timeout=5)
                path.write_bytes(before)
                self.assertEqual(self.cli("list"), [])
                self.assertEqual(list(self.exported.parent.iterdir()), [self.exported])

    def test_verifier_failure_still_publishes_an_incomplete_receipt(self):
        from unittest.mock import patch
        from experiment_exchange import review
        from experiment_executor import work
        from experiment_store import submit
        self.export()
        self.review(self.returned())
        home = self.root / "private/runtime"
        manifest, cases, raw = review(home, self.path, str(self.answers))
        run, _ = submit(home, manifest, cases, uuid4().hex, returned=raw)
        with patch("experiment_executor.score", side_effect=ValueError("do-not-print")):
            work(home, run)
        result = self.cli("show", run)
        self.assertEqual((result["status"], result["graded"], result["passed"]), ("incomplete", 0, 0))
        self.assertTrue(all(job["state"] == "failed" and job["output_hash"] for job in result["jobs"]))

    def test_declined_uncertain_and_invalid_are_preserved(self):
        for status in ("uncertain", "invalid"):
            self.export()
            returned = self.returned()
            returned["answers"][0].update(status="declined", output=None)
            returned["answers"][1].update(status=status, output=None)
            run = self.finished(self.submit(self.review(returned))["id"])
            self.assertEqual([j["record"]["status"] for j in run["jobs"]], ["declined", status])
            self.assertEqual((run["status"], run["graded"], run["passed"]), ("incomplete", 0, 0))

    def test_linked_grade_checks_only_the_total_without_replacing_the_original(self):
        self.export()
        reply = self.returned()
        reply["answers"][0]["output"]["checks"] = 0  # Correct issued amount, incorrect breakdown.
        original = self.finished(self.submit(self.review(reply))["id"])
        run, root = original["id"], self.exported.parent
        self.assertEqual(original["passed"], 1)
        self.path.unlink()
        self.answers.unlink()
        before = {p.name: (p.stat().st_ino, p.read_bytes()) for p in root.iterdir()}
        preview = self.cli("preview-regrade", run)
        self.assertEqual(preview["rule"], "refund-issued-v1")
        self.assertFalse(preview["saved"])
        self.assertEqual(set(before), {p.name for p in root.iterdir()})
        request = ("regrade", run, "--digest", preview["digest"])
        grade = self.cli(*request)
        self.assertEqual((grade["graded"], grade["passed"], grade["model_calls"]), (2, 2, 0))
        self.assertEqual(grade["grade"]["outputs"], [j["output_hash"] for j in original["jobs"]])
        self.assertEqual(grade["grade"]["original"], hashlib.sha256(before["receipt.json"][1]).hexdigest())
        self.assertEqual(grade["grade"]["original_passed"], 1)
        self.assertEqual(self.cli("show", run), original)
        self.assertEqual(self.cli("show", run, "--grade", preview["rule"]), grade)
        self.assertTrue(self.cli("preview-regrade", run)["saved"])
        self.assertEqual(self.cli(*request), grade)
        self.assertEqual(self.cli("list")[0]["passed"], 1)
        self.assertEqual(len(self.cli("list")), 1)
        for name, (inode, raw) in before.items():
            path = root / name
            self.assertEqual((path.stat().st_ino, path.read_bytes()), (inode, raw))
        linked = root / grade["grade"]["file"]
        raw = linked.read_bytes()
        linked.write_bytes(raw + b"\n")
        self.cli("show", run, "--grade", preview["rule"], error="grade")
        self.cli(*request, error="grade")
        self.assertEqual(self.cli("show", run), original)
        linked.write_bytes(raw)
        path = root / "job-1-attempt-1.json"
        path.write_bytes(before[path.name][1] + b"\n")
        self.cli("show", run, "--grade", preview["rule"], error="original")
        self.cli(*request, error="original")
        path.write_bytes(before[path.name][1])
        self.assertEqual(self.cli("show", run, "--grade", preview["rule"]), grade)

    def test_citation_and_arithmetic_outcomes_stay_separate_on_a_saved_regrade(self):
        self.path = self.folder / "refunds-luna.yaml"
        self.export()
        subprocess.run([sys.executable, "-I", "-B", str(self.folder / "answer.py"), self.exported, self.answers],
                       env={"HOME": str(self.root)}, check=True, cwd=self.root, timeout=5)
        reply = json.loads(self.answers.read_bytes())
        first, second = [r["output"] for r in reply["answers"]]
        first["evidence"][2] = first["evidence"][0]  # Daily value right, one row repeated.
        second["numbers"]["issued"] += 10  # All six citations right, sum wrong.
        original = self.finished(self.submit(self.review(reply))["id"])
        run = original["id"]
        self.assertEqual([(j["numbers_ok"], j["evidence_ok"], j["correct_cells"], j["passed"])
                          for j in original["jobs"]], [(True, False, 5, False), (False, True, 6, False)])
        review = self.cli("preview-regrade", run)
        self.assertEqual((review["rule"], review["passed"]), ("refund-numbers-v1", 1))
        self.cli("regrade", run, "--digest", "0" * 64, error="Review")
        self.cli("show", run, "--grade", review["rule"], error="Save")
        self.assertFalse(list(self.exported.parent.glob("grade-*.json")))
        result = self.cli("regrade", run, "--digest", review["digest"])
        self.assertEqual([j["passed"] for j in result["jobs"]], [True, False])
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(self.cli("show", run), original)

    def daily_pair(self):
        self.path = self.folder / "refunds-luna.yaml"
        self.export()
        subprocess.run([sys.executable, "-IB", str(self.folder / "answer.py"), self.exported, self.answers],
                       env=self.env, check=True, cwd=self.root, timeout=5)
        reply = json.loads(self.answers.read_bytes())
        for cell in reply["answers"][1]["output"]["evidence"]:
            cell["column"] = "Today"
        return reply

    def test_daily_spelling_is_optional_and_never_replaces_either_earlier_grade(self):
        rule = "refund-daily-case-v2"
        strict = self.finished(self.submit(self.review(self.daily_pair()))["id"])
        run, folder = strict["id"], self.exported.parent
        self.assertEqual([j["correct_cells"] for j in strict["jobs"]], [6, 0])
        self.assertEqual(strict["passed"], 1)
        previous = self.cli("preview-regrade", run)
        self.assertEqual((previous["rule"], previous["passed"]), ("refund-numbers-v1", 2))
        numbers = self.cli("regrade", run, "--digest", previous["digest"])
        before = {p.name: (p.stat().st_ino, p.read_bytes()) for p in folder.iterdir()}
        self.path.unlink()
        self.answers.unlink()
        self.assertEqual(self.cli("show", run, "--explain"),
                         {**strict, "daily": {"rule": rule, "spelling_only": [1]}})
        preview = self.cli("preview-regrade", run, "--rule", rule)
        self.assertEqual((preview["version"], preview["passed"], preview["saved"]), (2, 2, False))
        self.assertEqual(preview["original"], hashlib.sha256(before["receipt.json"][1]).hexdigest())
        self.assertEqual(preview["outputs"], [j["output_hash"] for j in strict["jobs"]])
        self.cli("show", run, "--grade", rule, error="Save")
        self.cli("regrade", run, "--digest", preview["digest"], error="Review")
        self.cli("regrade", run, "--rule", rule, "--digest", previous["digest"], error="Review")
        self.assertEqual(set(before), {p.name for p in folder.iterdir()})
        request = ("regrade", run, "--rule", rule, "--digest", preview["digest"])
        result = self.cli(*request)
        self.assertEqual((result["passed"], result["model_calls"], result["grade"]["original_passed"]), (2, 0, 1))
        self.assertEqual([j["correct_cells"] for j in result["jobs"]], [6, 6])
        self.assertEqual([j["original_passed"] for j in result["jobs"]], [True, False])
        self.assertEqual(result["jobs"][1]["citations"], strict["jobs"][1]["citations"])
        self.assertEqual(result["events"], strict["events"])
        self.assertTrue(self.cli("preview-regrade", run, "--rule", rule)["saved"])
        self.assertEqual(result, self.cli(*request))
        self.assertEqual(self.cli("show", run), strict)
        self.assertEqual(self.cli("show", run, "--grade", previous["rule"]), numbers)
        self.assertEqual([r["passed"] for r in self.cli("list")], [1])
        for name, expected in before.items():
            path = folder / name
            self.assertEqual((path.stat().st_ino, path.read_bytes()), expected)
        for name in ("job-2-attempt-1.json", "receipt.json", "received.json", preview["file"]):
            with self.subTest(changed=name):
                path = folder / name
                raw = path.read_bytes()
                path.write_bytes(raw + b" ")
                reason = "linked grade" if name == preview["file"] else "original"
                self.cli("show", run, "--grade", rule, error=reason)
                self.cli(*request, error=reason)
                self.assertEqual(path.read_bytes(), raw + b" ")
                if name == preview["file"]:
                    self.assertEqual(self.cli("show", run), strict)
                    self.assertEqual(self.cli("show", run, "--grade", previous["rule"]), numbers)
                else:
                    self.assertNotIn("daily", self.cli("show", run, "--explain"))
                path.write_bytes(raw)
                self.assertEqual(self.cli("show", run, "--grade", rule), result)

    def test_daily_spelling_does_not_credit_wrong_rows_or_wrong_arithmetic(self):
        reply = self.daily_pair()
        first, second = [r["output"] for r in reply["answers"]]
        first["evidence"][0]["column"] = "Today"
        first["evidence"][2] = first["evidence"][0]
        second["numbers"]["issued"] += 1
        run = self.finished(self.submit(self.review(reply))["id"])["id"]
        self.assertEqual(self.cli("show", run, "--explain")["daily"]["spelling_only"], [])
        preview = self.cli("preview-regrade", run, "--rule", "refund-daily-case-v2")
        self.assertEqual([(s["numbers_ok"], s["correct_cells"], s["passed"]) for s in preview["scores"]],
                         [(True, 5, False), (False, 6, False)])

    def test_strict_explanation_retains_other_period_and_missing_cell_errors(self):
        reply = self.daily_pair()
        first, second = [r["output"] for r in reply["answers"]]
        first["evidence"][0]["column"] = "Today"
        first["evidence"][2]["column"] = "mtd"
        second["evidence"].pop()
        strict = self.finished(self.submit(self.review(reply))["id"])
        explained = self.cli("show", strict["id"], "--explain")
        self.assertEqual(explained["daily"]["spelling_only"], [])
        self.assertEqual(explained["jobs"][0]["remaining_issues"], ["Missing daily cells", "Wrong period"])
        self.assertEqual(explained["jobs"][1]["remaining_issues"], ["Missing daily cells"])
        self.assertEqual(self.cli("show", strict["id"]), strict)

    def test_daily_rule_changes_one_spelling_only(self):
        from copy import deepcopy
        from experiment_daily import measure
        clean = self.daily_pair()["answers"][1]["output"]
        case = self.task["items"][1]["data"]
        for choice in ("Today", "today", "TODAY", "tOday", "mtd", "fytd", "Today ", "", None):
            with self.subTest(column=choice):
                answer = deepcopy(clean)
                answer["evidence"][0]["column"] = choice
                saved = deepcopy(answer)
                self.assertEqual(measure(case, answer)["passed"], choice in ("today", "Today"))
                self.assertEqual(answer, saved)
        for change in (
            lambda a: a["evidence"].pop(),
            lambda a: a["evidence"].append(a["evidence"][1]),
            lambda a: a["evidence"][0].update(row="II_IND_CHECK"),
            lambda a: a["evidence"][1].update(value=1065),
            lambda a: a["evidence"][1].update(value="1066"),
            lambda a: a["evidence"][1].update(extra="today"),
            lambda a: a["numbers"].update(eft=1291, checks=65),
            lambda a: a["numbers"].update(issued=1357),
        ):
            answer = deepcopy(clean)
            change(answer)
            self.assertFalse(measure(case, answer)["passed"])

    def test_daily_spelling_requires_citations_and_preserves_missing_jobs(self):
        for mode in ("numbers only", "no cells", "partial"):
            with self.subTest(mode=mode):
                if mode == "numbers only":
                    self.export()
                    reply = self.returned()
                else:
                    if self.answers.exists():
                        self.answers.unlink()
                    reply = self.daily_pair()
                    if mode == "no cells":
                        for item in reply["answers"]:
                            item["output"]["evidence"].clear()
                    else:
                        reply["answers"].pop(0)
                run = self.finished(self.submit(self.review(reply))["id"])["id"]
                args = ("preview-regrade", run, "--rule", "refund-daily-case-v2")
                if mode != "partial":
                    self.assertNotIn("daily", self.cli("show", run, "--explain"))
                    self.cli(*args, error="citations")
                else:
                    grade = self.cli(*args)
                    self.assertEqual((grade["graded"], grade["passed"], grade["total"]), (1, 1, 2))
                    self.assertIsNone(grade["scores"][0])

    def test_regrading_partial_results_cannot_invent_coverage(self):
        self.export()
        data = self.returned()
        data["answers"].pop()
        run = self.finished(self.submit(self.review(data))["id"])["id"]
        review = self.cli("preview-regrade", run)
        result = self.cli("regrade", run, "--digest", review["digest"])
        self.assertEqual((result["status"], result["graded"], result["total"]), ("incomplete", 1, 2))
        self.assertNotIn("passed", result["jobs"][1])
        self.assertIsNone(result["grade"]["scores"][1])

    def test_offline_rule_on_the_original_recorded_data_does_not_run_another_job(self):
        for file, rule in (("sidework-experiment.yaml.example", "refund-issued-v1"),
                           ("words.yaml", "word-tokens-v1"), ("customs.yml", "customs-today-v1")):
            with self.subTest(file=file):
                self.path = self.folder / file
                preview = self.cli("preview", self.path)
                request = self.cli("confirm", self.path, "--digest", preview["digest"], "--key", uuid4().hex)
                run = request["id"]
                original = self.finished(run)
                review = self.cli("preview-regrade", run)
                self.assertEqual(review["rule"], rule)
                changed = self.cli("regrade", run, "--digest", review["digest"])
                self.assertEqual(changed["passed"], original["passed"])
                self.assertEqual(changed["events"], original["events"])
                self.assertEqual(changed["model_calls"], 0)
                self.assertEqual(self.cli("show", run), original)

    def test_secret_like_paths_and_agent_names_never_enter_receipts(self):
        for marker in ("sk-proj-do-not-print", "glpat-do-not-print", "github_pat_do_not_print", "xoxb-123-do-not-print"):
            with self.subTest(marker=marker):
                alias = self.path.with_name(marker + ".yaml")
                alias.write_bytes(self.path.read_bytes())
                self.cli("preview", alias, error="credential")
                self.export()
                reply = self.returned()
                reply["producer"] = marker
                self.review(reply, error="credential")
        self.assertFalse(list(self.folder.rglob("receipt.json")))

    def test_maximum_cells_can_be_added_without_rejecting_the_return(self):
        source = self.folder / "refunds.jsonl"
        case = json.loads(source.read_bytes())
        for table in ("table_II", "table_V"):
            case[table] = dict.fromkeys(case[table], 10**12)
        source.write_text(json.dumps(case))
        self.export()
        reply = self.returned()
        for row in reply["answers"]:
            row["output"] = {"eft": 2*10**12, "checks": 2*10**12, "issued": 4*10**12}
        run = self.finished(self.submit(self.review(reply))["id"])
        self.assertEqual(run["passed"], 2)

def stop_import(edge, *args):
    """Stop the accepting process without cleanup on either side of the file write."""
    from unittest.mock import patch
    from experiment_cli import command
    from experiment_store import save
    from sidework import home_path

    def interrupt(*values):
        if edge == "after":
            save(*values)
        os._exit(73)

    with patch("experiment_store.save", interrupt), patch("experiment_cli.launch", side_effect=AssertionError):
        command(list(args), home_path())
