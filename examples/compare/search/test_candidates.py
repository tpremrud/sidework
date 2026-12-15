"""Run from a standalone checkout without labels or a shared fixture."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def product(pid, title, brand="", color=""):
    return dict(product_id=pid, title=title, brand=brand, color=color)


def case(key, query, *products):
    return dict(id=key, title=query, query=query, products=products)


def run(candidate, *cases):
    script = Path(__file__).with_name(candidate + ".py")
    context = {"stats": {"brand": [20, 3, {"mug": 6, "reed": 1}]}}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "cases.json"
        path.write_text(json.dumps(dict(context=context, cases=cases)), encoding="utf-8")
        output = subprocess.check_output([sys.executable, "-IB", str(script), str(path)])
    return json.loads(output)


class Candidates(unittest.TestCase):
    def test_brand_and_title_score_before_color(self):
        row = case("brand", "Reed mug gold",
                   product("a", "mug", "Vale", "Gold"),
                   product("b", "mug", "Reed", "White"))
        for candidate in ("a", "b"):
            self.assertEqual(run(candidate, row), {"brand": ["b", "a"]})

    def test_tie_needs_matching_subject(self):
        row = case("tie", "GOLD mug",
                   product("a", "travel mug", color="White"),
                   product("b", "travel mug", color="Gold"),
                   product("c", "mug stand", color="gold"))
        self.assertEqual(run("a", row)["tie"], ["a", "b", "c"])
        self.assertEqual(run("b", row)["tie"], ["b", "a", "c"])

    def test_unknown_type_and_accessory_mentions_get_no_color_bonus(self):
        pair = [product("a", "tray with mug", color="Grey"),
                product("b", "tray with mug", color="Gold")]
        for query in ("gold", "gold mug", "gold jar"):
            self.assertEqual(run("b", case("unknown", query, *pair))["unknown"], ["a", "b"])

    def test_filtered_pair_keeps_ids_order_and_limit(self):
        products = [product(str(i).zfill(2), "cup") for i in reversed(range(12))]
        rows = [case("one", "cup", *products), case("two", "bowl"), case("three", "Reed", *products)]
        for candidate in ("a", "b"):
            full = run(candidate, *rows)
            self.assertEqual(full["one"], [str(i).zfill(2) for i in range(10)])
            self.assertEqual(full["two"], [])
            self.assertEqual(run(candidate, rows[2], rows[0]),
                             {key: full[key] for key in ("three", "one")})


if __name__ == "__main__":
    unittest.main()
