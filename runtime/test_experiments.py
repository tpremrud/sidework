"""Run the same experiment commands Projects uses against disposable files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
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
            ("Check two saved refund answers", "sk-proj-do-not-print", "credential"),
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
            (original.replace('"issued":82265', '"issued":1.5'), "amounts"),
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
