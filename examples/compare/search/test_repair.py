"""Small standalone checks using the supplied pair and invented products."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def rank(query, titles, script="repaired.py"):
    products = [{"product_id": str(i), "title": title, "brand": brand}
                for i, (title, brand) in enumerate(titles)]
    case = {"id": "test", "query": query, "products": products}
    data = {"cases": [case], "context": {"stats": {"brand": [100, 5, {}]}}}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "cases.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        output = subprocess.check_output(
            [sys.executable, "-IB", str(Path(__file__).with_name(script)), str(path)])
    return json.loads(output)["test"]


class Repair(unittest.TestCase):
    def test_requested_item_beats_repeated_excluded_terms(self):
        query = "crochet hook case without hooks"
        items = [("Crochet Hooks, Kmeivol 14 Sizes Crochet Kit, 3.5mm- 10mm "
                  "Ergonomic Crochet Hook Set for Arthritic Ha", "Kmeivol"),
                 ("Clover Getaway Bamboo Crochet Hook Case-", "Clover")]
        self.assertEqual(rank(query, items)[0], "1")

    def test_included_items_and_reverse_bundles(self):
        items = [("Pencil pouch WITH pencils", ""),
                 ("Pencil pouch, pencils included", ""),
                 ("Pencils with pencil pouch", ""),
                 ("Long canvas pencil pouch for school", "")]
        query = "pencil pouch without pencils"
        self.assertNotEqual(rank(query, items, "a.py")[0], "3")
        self.assertEqual(rank(query, items)[0], "3")

    def test_explicit_exclusion_and_ambiguous_compatibility(self):
        items = [("Brush holder includes brushes", ""),
                 ("Brush holder without brushes", ""),
                 ("Brush holder for brushes", ""),
                 ("Brush holder, brushes not included", "")]
        result = rank("brush holder without brushes", items)
        self.assertEqual(set(result[:2]), {"1", "3"})
        self.assertEqual(result[2:], ["2", "0"])

    def test_brand_and_unclear_queries_preserve_a(self):
        items = [("Husqvarna Viking Jade 20 Sewing Machine", "Husqvarna Viking"),
                 ("Sewing machines", "Other"), ("Sewing machines", "Other")]
        query = "sewing machines husqvarna viking"
        self.assertEqual(rank(query, items)[0], "0")
        for text in (query, "without", "without tools", "machines without",
                     "machines without tools without bags"):
            self.assertEqual(rank(text, items), rank(text, items, "a.py"))


if __name__ == "__main__":
    unittest.main()
