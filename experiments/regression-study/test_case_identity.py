"""Verify the record in the returned pair from its contents and the request independently."""
import json
from pathlib import Path
import tempfile
import unittest

from adjacent import has_grade, pending, prepare
from fixture import CANARY, ORIGINAL
from pane import Pane, SIZES, fingerprints, readers_released, stage


def two_cases(home):
    prepare(home)
    for name in ("alpha", "beta"):
        file = home / "saved" / name
        row = json.loads(file.read_bytes())
        row["cases"][0] = {"case_id": name + "-only", "units": "units"}
        row["manifest"]["display"] = {"scope": "Check " + name + " answers"}
        file.write_text(json.dumps(row, sort_keys=True))


class PairIdentity(unittest.TestCase):
    def check_pair(self, pane, key, name, other):
        before = len(pane.calls())
        frame = pane.screen(key, has_grade)
        self.assertEqual(pane.calls()[before:], ["show " + name])
        self.assertIn(name + "-only · units", frame)
        self.assertIn("Check " + name + " answers", frame)
        self.assertNotIn(other + "-only", frame)

    def test_newer_record_cannot_replace_the_pair_after_a_canceled_read(self):
        for width in SIZES:
            with self.subTest(width=width), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp).resolve()
                home = stage(folder, "354d48e")
                two_cases(home)
                original = fingerprints(home)
                pane = Pane(folder, home, width)
                try:
                    pane.start()
                    pane.step("down")
                    self.assertEqual(pane.step("enter")["opened"], "alpha")
                    held = pending(pane, "leave")
                    self.assertTrue(held["released_before_reply"])
                    self.assertFalse(held["stale"])

                    # A newer row arrives while Explore is visible. Return to the same case.
                    pane.step("arrive")
                    self.check_pair(pane, b"\t", "alpha", "beta")
                    self.assertEqual(pane.step("back")["opened"], "alpha")
                    history = pane.step("back")
                    self.assertEqual(history["rows"], ["beta", "alpha"])
                    self.assertEqual(history["focus"], "alpha")

                    # Prove the other case is distinct and reachable by explicit selection.
                    self.assertEqual(pane.step("up")["focus"], "beta")
                    self.assertEqual(pane.step("enter")["opened"], "beta")
                    self.check_pair(pane, b"\r", "beta", "alpha")
                    self.assertEqual(pane.finish(), 0)
                    self.assertTrue(readers_released(home))
                    self.assertEqual(fingerprints(home), original)
                    self.assertEqual((home / "answer").read_bytes(), ORIGINAL)
                    self.assertNotIn("blocked", pane.calls())
                    self.assertNotIn(CANARY.encode(), pane.raw)
                    self.assertFalse(any(p.is_file() for p in (home / "data").rglob("*")))
                finally:
                    pane.close()
