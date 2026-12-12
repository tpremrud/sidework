"""Offline end-to-end checks with the compact historical fixture."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[2] / "runtime" / "search_review.py"
FIXTURE = HERE / "fixtures"
PACKET = FIXTURE / "historical-us-v1.json"
PIN = "678fd9a96dc98fbe9fc7b1af3bd262787eefc9837adab168b683f436139c4fa0"


class SearchReviewTest(unittest.TestCase):
    def invoke(self, mode, *args, packet=PACKET, status=0):
        run = subprocess.run(
            [sys.executable, "-IB", str(CLI), mode, str(packet), "--sha256", PIN, *map(str, args)],
            capture_output=True, check=False,
        )
        self.assertEqual(run.returncode, status, run.stderr or run.stdout)
        return json.loads(run.stdout)

    def test_pinned_gain_stays_visible_on_regrade(self):
        focus = ("--pin", "us:91984", "--case", "us:80253")
        first = self.invoke("verify", "--rule", "priority", *focus)
        second = self.invoke("verify", "--rule", "irrelevant", *focus)
        self.assertEqual((first["queries"], first["judged_pairs"], first["changed_first"]), (8956, 181701, 1455))
        self.assertEqual((first["urgent_losses"], first["reverse_gains"]), (107, 114))
        self.assertEqual((second["urgent_losses"], second["reverse_gains"]), (80, 75))
        self.assertEqual(first["pin"]["id"], second["pin"]["id"])
        self.assertTrue(first["pin"]["in_filter"])
        self.assertFalse(second["pin"]["in_filter"])
        self.assertEqual(second["pin"]["after"]["product_id"], "B0757VK1YX")
        self.assertEqual(second["inspection"]["after"]["product_id"], "B087RMGJ2R")
        self.assertEqual(second, self.invoke("verify", "--rule", "irrelevant", *focus))

    def test_one_byte_damage_withholds_then_restore_recovers(self):
        expected = self.invoke("verify", "--rule", "priority")
        with tempfile.TemporaryDirectory() as tmp:
            packet = Path(tmp) / "packet.json"
            data = PACKET.read_bytes()
            packet.write_bytes(data.replace(b"deadliest", b"Deadliest", 1))
            self.assertEqual(packet.stat().st_size, len(data))
            failed = self.invoke("verify", "--rule", "priority", packet=packet, status=1)
            self.assertEqual(set(failed), {"status", "error"})
            self.assertEqual(failed["status"], "invalid")
            packet.write_bytes(data)
            self.assertEqual(expected, self.invoke("verify", "--rule", "priority", packet=packet))

    def test_public_handoff_and_offline_reply(self):
        task = self.invoke("handoff", "--case", "us:80253", "--case", "us:91984")
        self.assertEqual(task, json.loads((FIXTURE / "assignment.json").read_bytes()))
        for case in task["cases"]:
            for item in case["products"]:
                self.assertEqual(set(item), {"product_id", "title", "brand", "color"})
        grade = self.invoke("grade", "--assignment", FIXTURE / "assignment.json", "--reply", FIXTURE / "reply.json")
        self.assertEqual(grade, json.loads((FIXTURE / "grade.json").read_bytes()))
        self.assertEqual((grade["correct"], grade["expected"]), (2, 2))

    def test_excessive_json_depth_has_a_closed_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "reply.json"
            file.write_text("[" * 20000 + "0" + "]" * 20000)
            result = self.invoke("grade", "--assignment", FIXTURE / "assignment.json", "--reply", file, status=1)
            self.assertEqual(set(result), {"status", "error"})
            self.assertEqual(result["status"], "invalid")

    def test_reply_from_another_assignment_is_withheld(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "reply.json"
            reply = json.loads((FIXTURE / "reply.json").read_bytes())
            reply["assignment_sha256"] = "0" * 64
            file.write_text(json.dumps(reply))
            result = self.invoke("grade", "--assignment", FIXTURE / "assignment.json", "--reply", file, status=1)
            self.assertEqual(result["status"], "invalid")
            self.assertNotIn("correct", result)


if __name__ == "__main__":
    unittest.main()
