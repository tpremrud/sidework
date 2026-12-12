"""Exercise the live contract without a provider, credential or network connection."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/experiments"


class Offline(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.folder = self.root / "two statements"
        shutil.copytree(EXAMPLES, self.folder, ignore=shutil.ignore_patterns("results"))
        self.path = self.folder / "refunds-archil.yaml"
        self.env = {"HOME": str(self.root), "PATH": os.environ["PATH"],
                    "SIDEWORK_DATA_DIR": str(self.root / "data")}

    def cli(self, *args, error=None):
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "runtime/sidework.py"), "experiment", *args],
                              env=self.env, capture_output=True, text=True, timeout=10)
        if error is not None:
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn("never-reveal", proc.stdout + proc.stderr)
            self.assertIn(error, json.loads(proc.stderr)["error"])
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)


class Review(Offline):
    def test_plan_has_no_saved_answer_and_no_implicit_credential(self):
        p = self.cli("preview", self.path)
        self.assertEqual(p["case_ids"], ["2024-06-12"])
        self.assertEqual((p["jobs"], p["model_calls"], p["cost_usd"]), (2, 2, "1.20"))
        self.assertEqual(p["spec"]["dataset"]["disk"], "demo")
        self.assertEqual(p["hashes"]["note"], "0de717df7795f1b2534068e95025d6182ef09da23e12570ea43294a1973ce22b")
        self.assertEqual(p["digest"], self.cli("preview", self.path)["digest"])
        self.assertNotIn("saved_answers", json.dumps(p))
        self.assertNotIn("reference", json.dumps(p))
        self.assertFalse((self.folder / "results").exists())
        self.cli("confirm", self.path, "--digest", p["digest"], "--key", uuid4().hex, error="reservation")
        self.assertFalse((self.root / "data/runtime/controller.sqlite").exists())

    def test_unreviewed_variations_do_not_enter_the_queue(self):
        text = self.path.read_text()
        for a, b, error in [
            ("disk: demo", "disk: demo\n  path: local.jsonl", "dataset"),
            ("disk: demo", "disk: guessed", "Disk"),
            ("cases: 1", "cases: 10", "prepared"),
            ("cases: 1", "cases: 2", "max_jobs"),
            ("cases: 1", "cases: true", "cases"),
            ("max_jobs: 2", "max_jobs: 1", "max_jobs"),
            ('"1.20"', '"0.01"', "cost"),
            ('"1.20"', '"NaN"', "cost"),
            ('"1.20"', '1.20', "YAML"),
            ("retries_per_job: 0", "retries_per_job: 1", "retries"),
            ("timeout_seconds: 285", "timeout_seconds: 300", "timeout"),
            ("max_parallel: 2", "max_parallel: 12", "parallel"),
            ("archil-exec", "local", "backend"),
            ("{{source_rows}}", "{{answers}}", "prompt"),
            ("{{case_id}}", "$HOME", "prompt"),
            ("{{source_rows}}", "run $(cat /etc/passwd) {{source_rows}}", "prompt"),
            ("{{source_rows}}", "https://example.com {{source_rows}}", "prompt"),
            ("{{source_rows}}", "sk-proj-never-reveal {{source_rows}}", "credential"),
            ("{{source_rows}}", "Bearer never-reveal {{source_rows}}", "credential"),
            ("analyst-v1", "../answer", "note"),
            ("development.json", "../../answer.json", "manifest"),
            ("qwen2.5-7b-instruct-q4-k-m-v1", "other", "model"),
            ("refund-citations-v1", "refund-numbers-v1", "grader"),
        ]:
            with self.subTest(change=b[:22]):
                self.path.write_text(text.replace(a, b))
                self.cli("preview", self.path, error=error)
        self.assertFalse((self.folder / "results").exists())
        self.assertFalse((self.root / "data/runtime/controller.sqlite").exists())

    def test_note_packet_and_catalog_are_immutable(self):
        p = self.cli("preview", self.path)
        for name in ("development.json", "analyst-v1.md", "2024-06-12.json"):
            entry = self.folder / "treasury" / name
            saved = entry.read_bytes()
            entry.write_bytes(saved + b" ")
            self.cli("preview", self.path, error="changed")
            entry.write_bytes(saved)
        self.path.write_text(self.path.read_text().replace("Count repeated", "Count duplicate"))
        self.cli("confirm", self.path, "--digest", p["digest"], "--key", uuid4().hex, error="Inputs changed")
        self.assertFalse((self.folder / "results").exists())


class ReferenceChecks(Offline):
    def test_rejects_wrong_numbers_evidence_and_broken_output_separately(self):
        from experiment_verifier import check
        for day, amounts in [("2024-06-12", (1290, 66, 1356)), ("2025-04-16", (9108, 168, 9276))]:
            case = json.loads((self.folder / "treasury" / (day + ".json")).read_bytes())
            cells = [{"row": r["id"], "column": "today", "value": r["cells"]["today"]} for r in case["rows"]
                     if r["id"].endswith(("_EFT", "_CHECK"))]
            good = {"numbers": dict(zip(("eft", "checks", "issued"), amounts)), "evidence": cells}
            grade = check(case, json.dumps(good))
            self.assertTrue(grade["passed"])
            self.assertEqual(grade["reference"], good["numbers"])
            self.assertTrue(check(case, json.dumps({**good, "evidence": cells[::-1]}))["passed"])
            for bad in (dict(issued=0), dict(checks=True), dict(eft="1290"), dict(issued=amounts[2] + amounts[0])):
                g = check(case, json.dumps({**good, "numbers": {**good["numbers"], **bad}}))
                self.assertFalse(g["passed"] or g["numbers_ok"])
                self.assertTrue(g["evidence_ok"])
            for bad in (cells[:-1], cells + [cells[0]], cells[:1] * 6, cells + [None],
                        [dict(cells[0], value=-1), *cells[1:]], [dict(cells[0], value="224"), *cells[1:]],
                        [dict(cells[0], row="II_CBP"), *cells[1:]], [dict(cells[0], column="mtd"), *cells[1:]]):
                g = check(case, json.dumps({**good, "evidence": bad}))
                self.assertFalse(g["passed"] or g["evidence_ok"])
                self.assertTrue(g["numbers_ok"])
            for raw in ("", "{}", "[]", "null", '{"numbers":{},"numbers":{},"evidence":[]}', 'unfinished'):
                with self.assertRaises(ValueError):
                    check(case, raw)
            changed = deepcopy(case)
            changed["rows"].append(case["rows"][0])
            with self.assertRaises(ValueError):
                check(changed, json.dumps(good))
            changed = deepcopy(case)
            changed["rows"][1]["cells"]["today"] += 1
            with self.assertRaises(ValueError):
                check(changed, json.dumps(good))
