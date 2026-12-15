"""Offline checks using only the tiny invented catalog."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


HERE = Path(__file__).resolve().parent
grader = runpy.run_path(str(HERE / "grade.py"))
grade = grader["grade"]
compare = runpy.run_path(str(HERE / "compare.py"))["compare"]


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.data = grader["read"](HERE / "cases.json")
        self.labels = grader["read"](HERE / "labels.json")
        self.output = json.loads(subprocess.check_output(
            [sys.executable, "-IB", "current.py", "cases.json"], cwd=HERE))

    def test_baseline(self):
        self.assertEqual([order[0] for order in self.output.values()],
                         "p12 p22 p30 p41 p52 p60 p71 p82".split())
        for case in self.data["cases"]:
            for product in case["products"]:
                self.assertEqual(set(product), {"product_id", "title", "brand", "color"})
        metrics = grade(self.data, self.labels, self.output, "exact")["metrics"]
        self.assertEqual(metrics["Exact"], 7)
        self.assertEqual(metrics["Irrelevant"], 1)
        result = compare(self.labels, self.output, self.output)
        self.assertAlmostEqual(metrics["nDCG@10"], result["current_ndcg"], places=11)

    def test_saved_order_two_rules_and_severe_drop(self):
        changed = dict(self.output, q001=["p11", "p10", "p12"],
                       q005=["p50", "p52", "p51"], q006=["p61", "p60", "p62"])
        result = compare(self.labels, self.output, changed)
        self.assertEqual((result["gains"], result["losses"], result["severe_ids"]), (1, 2, ["q006"]))
        self.assertTrue(result["hold"])
        for rule, passed in [("exact", 6), ("acceptable", 7)]:
            report = grade(self.data, self.labels, changed, rule)
            self.assertEqual(sum(row["ok"] for row in report["rows"]), passed)
            self.assertEqual(report["metrics"]["Exact"], 6)
            self.assertAlmostEqual(report["metrics"]["nDCG@10"], result["candidate_ndcg"], places=11)

    def test_pair_uses_full_references(self):
        pair = {key: self.output[key] for key in ("q001", "q006")}
        self.data["cases"] = [c for c in self.data["cases"] if c["id"] in pair]
        self.labels["q006"]["p60"] = "S"
        report = grade(self.data, self.labels, pair, "exact")
        self.assertIn("none judged", report["rows"][1]["expected"])
        self.assertTrue(grade(self.data, self.labels, pair, "acceptable")["rows"][1]["ok"])
        with self.assertRaises(ValueError):
            compare(self.labels, self.output, pair)

    def test_reject_incomplete_duplicate_or_foreign(self):
        with self.assertRaises(ValueError):
            grader["unique"]([("q001", []), ("q001", [])])
        for order in [["p10"], ["p10", "p10", "p11"], ["p10", "p11", "p22"]]:
            bad = dict(self.output, q001=order)
            with self.assertRaises(ValueError):
                grade(self.data, self.labels, bad, "exact")
            with self.assertRaises(ValueError):
                compare(self.labels, self.output, bad)
        with self.assertRaises(ValueError):
            grade(self.data, self.labels, {}, "exact")
        del self.labels["q001"]["p10"]
        with self.assertRaises(ValueError):
            grade(self.data, self.labels, self.output, "exact")

    def test_converter_strips_labels_and_maps_ids(self):
        convert = runpy.run_path(str(HERE / "prepare.py"))["convert"]
        product = dict(product_id="x", title="cup", color="", brand="", label="E")
        rows = [dict(query_id=n, locale="us", query="cup", products=[product])
                for n in [91984, 3, 2, 30202, 1, 80253]]
        cases, labels, mapping = convert(rows)
        self.assertEqual(list(mapping.values()), [80253, 91984, 1, 2, 3, 30202])
        self.assertNotIn("label", cases[0]["products"][0])
        self.assertEqual(labels["q001"], {"x": "E"})
        with self.assertRaises(ValueError):
            convert(rows + rows)
