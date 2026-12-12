"""Small independent examples for orientation handling and malformed coverage."""

import json
import unittest

from prepare_discrete import coverage_terms, request
from prepare_study import json_line, sha
from score_discrete import score


def fixture():
    case = {
        "case": "case-1", "locale": "jp", "query_id": 1, "stratum": "priority",
        "views": [{"id": "view-1", "a": "before", "b": "after"}, {"id": "view-2", "a": "after", "b": "before"}],
        "labels": {"before": "E", "after": "I"}, "python_baseline": {"before": "E", "after": "E"},
    }
    requests = json_line({"id": "view-1"}) + json_line({"id": "view-2"})
    manifest = {"study": "offline-fixture", "requests_sha256": sha(requests), "cases": [case]}

    def response(identity, a, b):
        text = json.dumps({slot: {"label": label, "reason": "Fixture."} for slot, label in zip("ab", (a, b))})
        return json_line({"id": identity, "status": "completed", "text": text})

    responses = response("view-2", "I", "E") + response("view-1", "E", "I")
    return manifest, requests, responses


class DiscreteTest(unittest.TestCase):
    def test_orientation_remapping_and_control(self):
        manifest, requests, responses = fixture()
        result = score(manifest, requests, responses)
        self.assertEqual(result["status"], "descriptive")
        counts = result["aggregate"]
        self.assertEqual((counts["model_label_correct"], counts["python_label_correct"]), (4, 2))
        self.assertEqual(counts["model"]["priority_found"], 1)
        self.assertEqual(counts["agreed_products"], 2)

    def test_invalid_label_withholds_the_comparison(self):
        manifest, requests, responses = fixture()
        result = score(manifest, requests, responses.replace(b'\\"I\\"', b'\\"X\\"', 1))
        self.assertEqual(result["status"], "withheld")
        self.assertEqual(result["coverage"]["failures_by_status"], {"malformed": 1})
        self.assertNotIn("aggregate", result)

    def test_preparation_slots_are_public_and_discrete(self):
        product = {"title": "A cup", "color": "blue", "brand": ""}
        row = request("id-test", {"query": "blue cup", "a": product, "b": product})
        self.assertEqual(set(row), {"id", "input", "schema", "max_output_tokens"})
        for slot in ("a", "b"):
            self.assertFalse(row["schema"]["properties"][slot]["additionalProperties"])
            self.assertEqual(row["schema"]["properties"][slot]["properties"]["label"]["enum"], ["E", "S", "C", "I"])
        self.assertEqual(coverage_terms("CAFÉ niño", "es"), {"cafe", "niño"})
        self.assertTrue({"usb", "電器"}.issubset(coverage_terms("ＵＳＢ充電器", "jp")))


if __name__ == "__main__":
    unittest.main()
