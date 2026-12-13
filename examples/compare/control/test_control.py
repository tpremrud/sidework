"""Run against a reviewed copy of the nine-path example supplied as the first argument."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_control as ci


recipe = Path(__file__).resolve().parents[1] / "ci"


class Control(unittest.TestCase):
    def setUp(self):
        if not recipe.is_dir():
            self.skipTest("Pass the reviewed CI example directory to test_control.py")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "saved"
        self.project = Path(temp.name) / "CI paths"
        self.project.mkdir()
        for f in ("comparison.json", "cases.json", "labels.json", "swapped.py",
                  "legacy.py", "direct.py", "revised.py"):
            shutil.copyfile(recipe / f, self.project / f)
        self.fixed = self.project / "revised.py"

    def test_same_total_and_changed_rule(self):
        with patch.object(ci, "execute", wraps=ci.execute) as execute:
            result = ci.run(self.project, self.folder)
            self.assertEqual(execute.call_count, 3)
            scores = result["grades"]
            self.assertEqual(scores["standard"]["swapped"],
                             dict(selected=5, required=5, missing=["probe1", "probe2"],
                                  extra=["fixture1", "fixture2"], decision="Hold"))
            self.assertEqual(scores["no-leaks"]["swapped"]["missing"], [])
            parent = (self.folder / "decision.json").read_bytes()
            child = ci.run(self.project, self.folder, revision=self.fixed)
            self.assertEqual(child["pair_rule"], "standard")
            self.assertEqual(child["decision"], "Pass")
            self.assertEqual(child["full"]["no-leaks"]["swapped"]["extra"], ["probe1", "probe2"])
            self.assertEqual((self.folder / "decision.json").read_bytes(), parent)
            with self.assertRaisesRegex(ValueError, "Already checked"):
                ci.run(self.project, self.folder, revision=self.fixed)
            self.assertEqual([len(call.args[1]["cases"]) for call in execute.call_args_list],
                             [9, 9, 9, 2, 9])

    def test_failed_pair_stops_and_new_regression_blocks(self):
        ci.run(self.project, self.folder)
        bad = self.project / "bad.py"
        bad.write_bytes((self.project / "swapped.py").read_bytes() + b"\n")
        self.assertIsNone(ci.run(self.project, self.folder, revision=bad)["full"])
        bad.write_text('import sys,json\nprint(json.dumps({r["id"]:True for r in '
                       'json.load(open(sys.argv[1]))["cases"]}))')
        result = ci.run(self.project, self.folder, revision=bad)
        self.assertEqual(result["pair_grade"]["decision"], "Pass")
        self.assertEqual(result["decision"], "Hold")

    def test_tampered_evidence_and_changed_choices(self):
        ci.run(self.project, self.folder)
        with patch.object(ci, "execute", side_effect=AssertionError("Unexpected execution")):
            with self.assertRaises(ValueError):
                ci.run(self.project, self.folder, loss="probe2", revision=self.fixed)
            for name in ("handoff.json", "decision.json"):
                file = self.folder / name
                original = file.read_bytes()
                file.write_bytes(original.replace(b"probe1", b"probe2"))
                with self.assertRaises(ValueError):
                    ci.run(self.project, self.folder, revision=self.fixed)
                file.write_bytes(original)
            (self.project / "labels.json").write_text("{}")
            with self.assertRaises(ValueError):
                ci.run(self.project, self.folder, revision=self.fixed)

    def test_bad_outputs(self):
        for value in ('{}', '{"x":1}', '{"x":true,"x":false}'):
            with self.assertRaises(ValueError):
                ci.execute(f"print({value!r})".encode(), {"cases": [{"id": "x"}]})


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        recipe = Path(sys.argv.pop(1))
        if not recipe.is_dir():
            raise SystemExit("Missing CI example")
    unittest.main()
