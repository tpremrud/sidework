"""Exercise personal golden sets through the standalone CLI and fresh processes."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).with_name("search_checks.py")
GOLDEN = [
    {"id": "lamp", "query": "blue desk lamp", "expected": "lamp-blue", "before": "lamp-blue", "after": "lamp-red"},
    {"id": "kettle", "query": "steel kettle", "expected": "kettle-steel", "before": "kettle-glass", "after": "kettle-steel"},
    {"id": "chair", "query": "oak chair", "expected": "chair-oak", "before": "chair-oak", "after": "chair-oak"},
    {"id": "mug", "query": "white mug", "expected": "mug-white", "before": "mug-red", "after": "mug-glass"},
]


class PersonalSearchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "golden.jsonl"
        self.source.write_text("".join(json.dumps(row) + "\n" for row in GOLDEN), encoding="utf-8")
        self.env = {"PATH": os.environ["PATH"], "SIDEWORK_DATA_DIR": str(self.root / "data")}

    def call(self, *argv, status=0):
        result = subprocess.run([sys.executable, "-IB", str(CLI), *map(str, argv)],
                                env=self.env, capture_output=True, check=False, timeout=5)
        self.assertEqual(result.returncode, status, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def import_run(self):
        return self.call("import", self.source, "--name", "Catalog sample")

    def test_import_counts_and_reopens_without_original_source(self):
        run = self.import_run()
        self.assertEqual(run["counts"], {"lost": 1, "gained": 1, "stayed_right": 1, "both_wrong": 1})
        self.assertEqual((run["before_matches"], run["after_matches"], run["selected_id"]), (2, 2, "lamp"))
        self.assertEqual(run, self.import_run())
        self.source.unlink()
        reopened = self.call("show", run["run_id"])
        self.assertEqual(reopened, run)
        self.assertEqual(self.call("list")["runs"], [
            {"run_id": run["run_id"], "name": "Catalog sample", "total": 4},
        ])

    def test_export_is_label_free_stable_and_specific_to_the_run(self):
        run = self.import_run()
        task = self.call("export", run["run_id"])
        self.assertEqual(set(task), {"schema", "assignment_sha256", "rows"})
        self.assertEqual(task["schema"], "sidework.search-checks.assignment.v1")
        self.assertEqual(task["rows"], [{"id": row["id"], "query": row["query"]} for row in GOLDEN])
        self.assertEqual(task, self.call("export", run["run_id"]))
        renamed = self.call("import", self.source, "--name", "Another release")
        self.assertNotEqual(task["assignment_sha256"], self.call("export", renamed["run_id"])["assignment_sha256"])

    def reply(self, run_id, choices):
        task = self.call("export", run_id)
        path = self.root / "reply.json"
        payload = {"schema": "sidework.search-checks.reply.v1", "assignment_sha256": task["assignment_sha256"],
                   "results": [{"id": key, "actual": value} for key, value in choices.items()]}
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_check_keeps_misses_and_missing_separate_on_restart(self):
        run_id = self.import_run()["run_id"]
        reply = self.reply(run_id, {"lamp": "lamp-blue", "kettle": "kettle-glass", "chair": "chair-pine"})
        grade = self.call("check", run_id, reply)
        self.assertEqual((grade["coverage"], grade["matched"], grade["total"]), ("incomplete", 1, 4))
        self.assertEqual([row["outcome"] for row in grade["rows"]],
                         ["fixed_loss", "lost_win", "new_regression", "missing"])
        self.assertEqual(grade["rows"][-1]["expected"], "mug-white")
        self.assertIsNone(grade["rows"][-1]["actual"])
        self.assertEqual(self.call("check", run_id, reply), grade)
        reply.unlink()
        summary = self.call("show", run_id)
        self.assertIsNone(summary["candidate"])
        self.assertEqual(summary["candidates"], [{"version": 1, "candidate_id": grade["candidate_id"]}])
        self.assertEqual(summary["latest_candidate_id"], grade["candidate_id"])
        self.assertEqual(self.call("show", run_id, "--candidate", grade["candidate_id"])["candidate"], grade)


if __name__ == "__main__":
    unittest.main()
