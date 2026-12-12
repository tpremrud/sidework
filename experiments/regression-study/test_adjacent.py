"""Reproduce faults on their actual parents before and after the adjacent repair."""
import unittest

from adjacent import observe


class Neighbors(unittest.TestCase):
    def test_inspection_rechecks_the_open_record(self):
        for version in ("7784915", "bdad918", "354d48e"):
            with self.subTest(version=version):
                trace = observe(version, 34, "inspect")
                self.assertEqual(trace["stale"], version == "7784915")
                self.assertEqual(trace["during"], [] if version == "7784915" else ["show alpha"])
                self.assertTrue(trace["recovered"])
                self.assertTrue(trace["safe"])

    def test_damage_while_away_was_already_covered_on_the_parent(self):
        for version in ("7784915", "bdad918", "354d48e"):
            with self.subTest(version=version):
                trace = observe(version, 95, "away")
                self.assertFalse(trace["stale"])
                self.assertEqual(trace["during"], ["show alpha"])
                self.assertTrue(trace["recovered"])
                self.assertTrue(trace["safe"])

    def test_abandoning_a_pending_inspection_stops_the_reader(self):
        for version in ("bdad918", "0c18cdd", "354d48e"):
            with self.subTest(version=version):
                trace = observe(version, 34, "leave")
                self.assertEqual(trace["released_before_reply"], version != "bdad918")
                self.assertFalse(trace["stale"])
                self.assertTrue(trace["recovered"])
                self.assertTrue(trace["safe"])

    def test_an_expired_success_is_withheld_even_if_the_old_reader_survives(self):
        for version in ("bdad918", "0c18cdd", "354d48e"):
            with self.subTest(version=version):
                trace = observe(version, 95, "expiry")
                self.assertEqual(trace["released_before_reply"], version != "bdad918")
                self.assertIn("Evidence unavailable", trace["observed"])
                self.assertFalse(trace["stale"])
                self.assertTrue(trace["recovered"])
                self.assertTrue(trace["safe"])
