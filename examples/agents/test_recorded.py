"""The recorded answers are usable only with the exact June assignment."""
from hashlib import sha256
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class Recorded(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.home), SIDEWORK_DATA_DIR=str(self.home/"library"))
        cases = self.home / "input"
        shutil.copytree(ROOT/"examples/experiments", cases, ignore=shutil.ignore_patterns("results"))
        self.path = cases / "refunds-luna.yaml"
        plan = self.cli("preview", self.path)
        self.assertFalse(plan["availability"]["ready"])
        task = self.cli("export", self.path, "--digest", plan["digest"], "--key", uuid4().hex)
        self.raw = Path(task["path"]).read_bytes()
        self.task = self.home / "recipient" / "task.json"
        self.task.parent.mkdir()
        self.task.write_bytes(self.raw)
        self.answers = self.home / "saved pair.json"

    def cli(self, *args):
        out = subprocess.check_output([sys.executable, "-B", ROOT/"runtime/sidework.py",
                                       "experiment", *args], env=self.env, cwd=ROOT, timeout=15)
        return json.loads(out)

    def call(self, dest=None):
        return subprocess.run([sys.executable, "-IB", HERE/"recorded.py", self.task, dest or self.answers],
                              cwd=self.home, env={}, timeout=5, capture_output=True)

    def test_original_is_still_strict(self):
        self.assertEqual(self.call().returncode, 0)
        preview = self.cli("preview-import", self.path, self.answers)
        self.assertEqual(self.cli("list"), [])
        self.assertNotEqual(self.call().returncode, 0)
        result = self.cli("import", self.path, self.answers, "--digest", preview["digest"], "--key", uuid4().hex)
        run = json.loads(self.raw)["run"]
        self.answers.unlink()
        self.task.unlink()
        until = time.monotonic() + 8
        shown = self.cli("show", run)
        while not shown["finished_at"] and time.monotonic() < until:
            time.sleep(0.07)
            shown = self.cli("show", run)
        self.assertIsNotNone(shown["finished_at"], shown["status"])
        self.assertEqual((shown["graded"],shown["passed"],shown["model_calls"]), (2,1,0))
        self.assertTrue(all(j["numbers_ok"] for j in shown["jobs"]))
        self.assertEqual([j["correct_cells"] for j in shown["jobs"]], [6,0])
        self.assertEqual(result["id"],run)

    def test_different_question_never_relabels_a_recording(self):
        for text in (self.raw.replace(b"Today", b"Month"), self.raw.replace(b"job-1", b"job-2"),
                     b'{"run":"fake",' + self.raw[1:], b"null", b"x"*65537):
            self.assertNotEqual(text, self.raw)
            self.task.write_bytes(text)
            result = self.call()
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertFalse(self.answers.exists())

    def test_changed_prompt_with_recalculated_hash_is_a_different_task(self):
        task = json.loads(self.raw)
        item = task["items"][1]
        item.pop("input_sha256")
        item["input"] += "Use a different period."
        hashed = json.dumps([task["run"],task["task"],item], sort_keys=True, separators=(",", ":"))
        item["input_sha256"] = sha256(hashed.encode()).hexdigest()
        self.task.write_text(json.dumps(task))
        self.assertNotEqual(self.call().returncode, 0)
        self.assertFalse(self.answers.exists())

    def test_reserved_and_existing_files(self):
        self.assertNotEqual(self.call(self.task.with_name("received.json")).returncode, 0)
        self.assertFalse(self.task.with_name("received.json").exists())
        self.answers.write_bytes(b"keep me")
        self.assertNotEqual(self.call().returncode, 0)
        self.assertEqual(self.answers.read_bytes(), b"keep me")


if __name__ == "__main__":
    unittest.main()
