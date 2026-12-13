"""Black-box checks for the example, independent of the SideWork runtime."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


def invoke(script, *args):
    return subprocess.check_output([sys.executable, "-IB", HERE / script, *args], stderr=subprocess.PIPE)


class Selection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cases = HERE / "cases.json"
        self.output = self.root / "output.json"

    def grade(self, rule):
        return json.loads(invoke("grade.py", self.cases, HERE / "labels.json", self.output, rule))

    def test_same_count_hides_four_disagreements(self):
        self.output.write_bytes(invoke("swapped.py", self.cases))
        result = self.grade("standard")
        self.assertEqual(result["metrics"], {"Selected": 5, "Required": 5, "Missing": 2, "Extra": 2})
        self.assertEqual({r["id"] for r in result["rows"] if not r["ok"]},
                         {"probe1", "probe2", "fixture1", "fixture2"})
        self.assertEqual(self.grade("no-leaks")["metrics"],
                         {"Selected": 5, "Required": 3, "Missing": 0, "Extra": 2})

    def test_manifest_controls_and_file_drop(self):
        config = json.loads((HERE / "comparison.json").read_bytes())
        for candidate, count in zip(config["candidates"], (4, 5, 7), strict=True):
            self.output.write_bytes(invoke(candidate["file"], self.cases))
            self.assertEqual(self.grade("standard")["metrics"]["Selected"], count)
        self.output.write_bytes(invoke("revised.py", self.cases))
        self.assertTrue(all(row["ok"] for row in self.grade("standard")["rows"]))
        self.assertEqual(self.grade("no-leaks")["metrics"]["Extra"], 2)

    def test_repair_keeps_root_and_restores_probe_with_full_labels(self):
        pair = self.root / "pair.json"
        data = json.loads(self.cases.read_bytes())
        data["cases"] = data["cases"][:2]
        pair.write_text(json.dumps(data))
        self.cases = pair
        for script, flags in (("legacy.py", [False, True]), ("swapped.py", [True, False]),
                              ("revised.py", [True, True])):
            self.output.write_bytes(invoke(script, pair))
            self.assertEqual([r["ok"] for r in self.grade("standard")["rows"]], flags)
        for broken in ({"root": True}, {"root": 1, "probe1": True}):
            self.output.write_text(json.dumps(broken))
            with self.assertRaises(subprocess.CalledProcessError):
                self.grade("standard")

    def test_convert_preserves_identity_and_refuses_duplicates(self):
        paths = self.root / "paths.txt"
        dest = self.root / "project"
        paths.write_text("test/leakers/test_jet.py\ntest/regrtestdata/test_jet.py\n")
        invoke("prepare.py", paths, dest)
        self.assertEqual(json.loads((dest / "labels.json").read_bytes()),
                         {"test:leakers:test_jet.py": "probe", "test:regrtestdata:test_jet.py": "skip"})
        with self.assertRaises(subprocess.CalledProcessError):
            invoke("prepare.py", paths, dest)
        paths.write_text("test/test_one.py\ntest/test_one.py\n")
        with self.assertRaises(subprocess.CalledProcessError):
            invoke("prepare.py", paths, self.root / "other")


if __name__ == "__main__":
    unittest.main()
