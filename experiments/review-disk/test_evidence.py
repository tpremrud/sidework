"""The same grade contract runs on a local fixture or an isolated worker."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence as ev


def fixture(n=24):
    def slot(exact):
        return {"exact": exact, "irrelevant": 100 - exact, "complement": 0, "substitute": 0, "reason": "fixture"}
    def score(i, flip):
        before = slot(99 - i)
        after = slot(i)
        a, b = (after, before) if flip else (before, after)
        return {"a": a, "b": b}
    rows = []
    for i in range(n):
        cid = f"pair-{i + 1:03d}"
        rows.append({"case": cid, "query_id": i, "labels": {"before": "E", "after": "I" if i % 2 else "C"},
                     "tie": ev.sha(f"sidework-triage-v1|queue|{i}".encode()),
                     "views": [{"id": cid + "-1", "a": "before", "b": "after"},
                               {"id": cid + "-2", "a": "after", "b": "before"}]})
    return rows, [[score(i, j) for i in range(n)] for j in range(2)]


class EvidenceTests(unittest.TestCase):
    def test_manual_slot_has_no_model_credit(self):
        rows, views = fixture()
        views[1][22]["b"]["complement"] += 2
        left, right = [[ev.check_rating(x) for x in side] for side in views]
        grade = ev.rank(rows, left, right)
        self.assertEqual(grade["queue"], ["pair-023"] + [f"pair-{i:03d}" for i in range(1, 20)])
        self.assertEqual(grade["invalid"], [{"id": "pair-023-2", "sums": [100, 102]}])
        self.assertEqual(grade["counts"]["priority"], {"manual": 1, "assisted": 19, "reverse": 0})
        self.assertEqual(grade["counts"]["irrelevant"], {"manual": 0, "assisted": 9, "reverse": 0})
        self.assertEqual(grade["strict"], "withheld")

    def test_slot_role_reversal_changes_the_risk(self):
        rows, views = fixture()
        views[1][0]["a"], views[1][0]["b"] = views[1][0]["b"], views[1][0]["a"]
        grade = ev.rank(rows, *[[ev.check_rating(x) for x in side] for side in views])
        self.assertEqual(grade["strict"], "complete")
        self.assertNotIn("pair-001", grade["queue"])
        self.assertEqual(grade["queue"][0], "pair-002")

    def test_missing_extra_reassignment_and_spoofed_tie_are_refused(self):
        for change in ("omitted", "extra", "reversed", "renamed", "duplicate", "tie"):
            rows, views = fixture()
            if change == "omitted":
                views[1].pop()
            if change == "extra":
                views[0].append(views[0][1])
            if change == "reversed":
                rows[1]["views"][1]["a"] = "before"
            if change == "renamed":
                rows[2]["views"][0]["id"] = "pair-777-1"
            if change == "duplicate":
                rows[5]["query_id"] = 0
            if change == "tie":
                rows[0]["tie"] = "0" * 64
            with self.subTest(change=change), self.assertRaises(ValueError):
                ev.rank(rows, *[[ev.check_rating(x) for x in side] for side in views])

    def test_extra_invalidity_withholds_the_diagnostic(self):
        rows, views = fixture()
        for r in [1, 2]:
            views[1][r]["a"]["exact"] += 2
        with self.assertRaises(ValueError):
            ev.rank(rows, *[[ev.check_rating(x) for x in side] for side in views])

    def test_non_numbers_or_ambiguous_fields_are_not_ratings(self):
        for value in (True, -1, 101, "98", None, 98.0):
            x = fixture()[1][0][1]
            x["a"]["exact"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                ev.check_rating(x)
        with self.assertRaises(ValueError):
            ev.parsed(b'{"x":1,"x":2}')

    def test_byte_swap_and_symlink_withhold(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "file"
            file.write_bytes(b"aaa")
            pin = hashlib.sha256(file.read_bytes()).hexdigest()
            self.assertEqual(ev.checked(file, pin, 3), b"aaa")
            file.write_bytes(b"bbb")
            with self.assertRaises(ValueError):
                ev.checked(file, pin, 3)
            file.rename(file.with_suffix(".old"))
            file.symlink_to(file.with_suffix(".old"))
            with self.assertRaises((ValueError, OSError)):
                ev.checked(file, ev.sha(b"bbb"), 3)


if __name__ == "__main__":
    unittest.main()
