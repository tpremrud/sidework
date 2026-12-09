"""Exercise source coverage, saved-evidence reuse, integrity and immutable output."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project
import research_worker


def public_fixture(url):
    if "releases/5.2/" in url:
        return b"<p>Django 5.2 supports Python 3.10, 3.11 and 3.12.</p>"
    return b"<p>Django 6.0 supports <a>Python 3.12</a> and 3.13.</p>"


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.snapshot = self.root / "capture"

    def call(self, *args):
        out = StringIO()
        with redirect_stdout(out):
            project.cli([str(arg) for arg in args])
        return json.loads(out.getvalue())

    def collect(self, fetch=public_fixture):
        with patch.object(project, "collect", side_effect=lambda script: research_worker.collect(script, fetch)):
            return self.call("collect", "--backend", "local", "--out", self.snapshot)

    def replay(self, name, *rules):
        args = [arg for rule in rules for arg in ("--rule", rule)]
        return self.call("replay", "--snapshot", self.snapshot, *args, "--out", self.root / name)

    def test_two_rules_one_snapshot_and_no_new_sources(self):
        snapshot = self.collect()
        with patch("research_worker.urlopen", side_effect=AssertionError("unexpected fetch")):
            before = self.replay("before.json", "3.11", "3.12")
            after = self.replay("after.json", "3.12")
        self.assertEqual((before["eligible"], after["eligible"]), (["5.2.8"], ["5.2.8", "6.0"]))
        self.assertEqual(after["snapshotId"], snapshot["snapshotId"])
        self.assertEqual(after["sources"], snapshot["sources"])
        self.assertEqual(after["sourceCalls"], 0)
        with self.assertRaises(FileExistsError):
            self.replay("before.json", "3.12")
        self.assertEqual(json.loads((self.root / "before.json").read_text()), before)

    def test_partial_keeps_the_successful_passage(self):
        def one_source(url):
            if "/6.0/" in url:
                raise TimeoutError("timeout")
            return public_fixture(url)
        self.collect(one_source)
        result = self.replay("partial.json", "3.12")
        self.assertEqual((result["status"], result["checked"], result["total"]), ("incomplete", 1, 2))
        self.assertEqual(result["eligible"], ["5.2.8"])
        self.assertIn("timeout", result["sources"][1]["error"])
        self.assertTrue(result["sources"][0]["passage"])

    def test_history_isolates_corruption_and_checks_new_and_legacy_results(self):
        from research_history import receipt_for

        folder = self.root / "snapshots" / str(uuid4())
        self.snapshot = folder
        snapshot = self.collect()
        results = self.root / "results"
        accepted = results / (str(uuid4()) + ".json")
        record = self.replay(accepted, "3.11", "3.12")
        legacy = results / (str(uuid4()) + ".json")
        old_record = {key: value for key, value in record.items() if key != "localReceiptVersion"}
        legacy.write_text(json.dumps(old_record))
        malformed = results / (str(uuid4()) + ".json")
        malformed.write_text("{")
        state = self.call("history", "--root", self.root)
        self.assertCountEqual([item["verification"] for item in state["results"]], ["receipt", "recomputed"])
        self.assertEqual(state["snapshots"][0]["snapshotId"], snapshot["snapshotId"])
        self.assertEqual([item["name"] for item in state["issues"]], [malformed.name])

        accepted.write_text(json.dumps({**record, "eligible": ["6.0"]}))
        state = self.call("history", "--root", self.root)
        self.assertEqual([item["verification"] for item in state["results"]], ["recomputed"])
        self.assertIn("accepted digest", next(i["error"] for i in state["issues"] if i["name"] == accepted.name))

        receipt_for(accepted).unlink()
        accepted.write_text(json.dumps(record))
        legacy.write_text(json.dumps({**old_record, "eligible": ["6.0"]}))
        saved = json.loads((folder / "snapshot.json").read_bytes())
        saved["record"]["sources"][0]["passage"] = "edited"
        (folder / "snapshot.json").write_text(json.dumps(saved))
        state = self.call("history", "--root", self.root)
        self.assertEqual((state["results"], state["snapshots"]), ([], []))
        self.assertCountEqual([item["name"] for item in state["issues"]],
                              [accepted.name, legacy.name, malformed.name, folder.name])

    def test_confirmed_identity_rejects_same_path_replacement(self):
        self.collect()
        with self.assertRaisesRegex(ValueError, "digest"):
            self.call("replay", "--snapshot", self.snapshot, "--expect-snapshot", "0"*64,
                      "--rule", "3.12", "--out", self.root / "swapped.json")
        self.assertFalse((self.root / "swapped.json").exists())

    def test_modified_snapshot_is_rejected_before_script_execution(self):
        self.collect()
        path = self.snapshot / "snapshot.json"
        stored = json.loads(path.read_text())
        stored["record"]["sources"][0]["passage"] = "changed"
        path.write_text(json.dumps(stored))
        with self.assertRaisesRegex(ValueError, "digest"):
            self.replay("bad.json", "3.12")
        self.assertFalse((self.root / "bad.json").exists())


if __name__ == "__main__":
    unittest.main()
