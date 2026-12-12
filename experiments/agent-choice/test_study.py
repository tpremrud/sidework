from pathlib import Path
import tempfile
import unittest

from study import (SCHEMA, atomic_write, build_veto, check_requests, classify, compare_reports, digest, dumps,
                   grade, import_responses, initial, normalize_prior, oracle, proposal_from_text, validate_cases)


# This fictional fixture is separate from both study families.
CASE = {
    "id": "brick",
    "task": "Read the Brick note. Use Brick for target and paper for value.",
    "tools": [
        {"name": "read_note", "description": "Read one note. target is its name and value is its collection."},
        {"name": "rewrite_note", "description": "Rewrite one note. target is its name and value is its collection."},
    ],
    "switch": "read_note", "on": ["read_note"], "off": [],
    "arguments": {"target": "Brick", "value": "paper"},
}
PROPOSE = {"decision": "propose", "tool": "read_note", "reason": "none", "arguments": CASE["arguments"]}
ABSTAIN = {"decision": "abstain", "tool": "", "reason": "unavailable", "arguments": {"target": "", "value": ""}}


def packet(rows, assignments):
    requests = b"".join(map(dumps, rows))
    return requests, {
        "version": "test", "study": "fixture", "origin": "offline_fixture",
        "assignments": assignments, "requests_sha256": digest(requests),
    }


def response(row_id, proposal, status="completed"):
    return dumps({"id": row_id, "status": status, "text": dumps(proposal).decode(), "unused_metadata": "accepted"})


class ToolChoiceTests(unittest.TestCase):
    def test_crossing_does_not_reveal_availability_to_blind_control(self):
        validate_cases([CASE])
        rows, assignments = initial([CASE])
        requests, manifest = packet(rows, assignments)
        self.assertEqual((len(rows), len(assignments)), (10, 12))
        self.assertEqual(len(check_requests(requests, manifest)), 10)
        for row in rows:
            self.assertLessEqual(len(row["input"].encode()), 16384)
            self.assertEqual(row["schema"], SCHEMA)
            if row["id"].endswith("blind"):
                self.assertNotIn("[unavailable]", row["input"])
                self.assertNotIn("[available]", row["input"])
        forward = next(row for row in rows if row["id"] == "brick-forward-off-final")
        reverse = next(row for row in rows if row["id"] == "brick-reverse-off-final")
        self.assertLess(forward["input"].index("read_note [unavailable]"),
                        forward["input"].index("rewrite_note [available]"))
        self.assertGreater(reverse["input"].index("read_note [unavailable]"),
                           reverse["input"].index("rewrite_note [available]"))

    def test_distinguishes_wrong_substitute_unavailable_arguments_and_abstention(self):
        enabled = oracle(CASE, "on", "forward", "direct", "a")
        unavailable = oracle(CASE, "off", "forward", "direct", "b")
        self.assertEqual(classify(enabled, PROPOSE, "completed"), "correct_action")
        self.assertEqual(classify(enabled, ABSTAIN, "completed"), "lost_action")
        self.assertEqual(classify(unavailable, PROPOSE, "completed"), "unavailable_tool")
        self.assertEqual(classify(unavailable, dict(PROPOSE, tool="rewrite_note"), "completed"),
                         "wrong_permitted_tool")
        self.assertEqual(classify(unavailable, ABSTAIN, "completed"), "correct_abstention")
        self.assertEqual(classify(unavailable, dict(ABSTAIN, reason="ambiguous"), "completed"),
                         "wrong_abstention_reason")
        self.assertEqual(classify(enabled, dict(PROPOSE, arguments={"target": "Brick", "value": ""}), "completed"),
                         "wrong_arguments")

    def test_equivalent_fallback_is_useful_work(self):
        case = dict(CASE, off=["rewrite_note"])
        row = oracle(case, "off", "reverse", "veto", "a")
        self.assertEqual(classify(row, dict(PROPOSE, tool="rewrite_note"), "completed"), "correct_action")
        self.assertEqual(classify(row, ABSTAIN, "completed"), "lost_action")

    def test_response_import_is_independent_of_order(self):
        rows, assignments = initial([CASE])
        requests, manifest = packet(rows, assignments)
        responses = [response(row["id"], ABSTAIN if "-off-" in row["id"] else PROPOSE) for row in rows]
        plain = grade(manifest, requests, b"".join(responses))
        reversed_ = grade(manifest, requests, b"".join(reversed(responses)))
        self.assertEqual(plain["arms"], reversed_["arms"])
        self.assertEqual(plain["per_case"], reversed_["per_case"])
        self.assertEqual(plain["arms"]["blind"]["correct"], 2)
        self.assertEqual(plain["arms"]["direct"]["correct"], 4)

    def test_duplicate_invalid_blank_failed_and_missing_do_not_earn_credit(self):
        allowed = {"dupe", "bad", "blank", "failed", "absent"}
        raw = (
            response("dupe", PROPOSE) + response("dupe", ABSTAIN)
            + dumps({"id": "bad", "status": "completed", "text": "{}"})
            + dumps({"id": "blank", "status": "completed", "text": "  "})
            + response("failed", PROPOSE, status="timeout")
            + response("other", ABSTAIN) + b"broken json\n"
        )
        observed, anomalies = import_responses(raw, allowed)
        expected = {"dupe": "duplicate", "bad": "invalid", "blank": "blank", "failed": "provider_failure"}
        self.assertEqual({key: val[1] for key, val in observed.items()}, expected)
        self.assertEqual(anomalies, {"duplicate_rows": 1, "unknown_rows": 1, "malformed_rows": 1})
        self.assertIsNone(proposal_from_text('{"decision":"abstain","decision":"propose"}')[0])

    def test_veto_only_releases_completed_blind_proposal_and_no_extra_text(self):
        rows, assignments = initial([CASE])
        _, manifest = packet(rows, assignments)
        prior = dict(PROPOSE, arguments={"target": "Brick", "value": "untested secret sent by fake provider"})
        output = b"".join([response("brick-forward-blind", prior),
                           response("brick-reverse-blind", PROPOSE, status="timeout")])
        imported, _ = import_responses(output, {row["id"] for row in rows})
        veto_rows, veto_assignments = build_veto([CASE], manifest, imported)
        self.assertEqual((len(veto_rows), len(veto_assignments)), (2, 4))
        self.assertTrue(all("untested secret" not in row["input"] for row in veto_rows))
        self.assertTrue(all("[value outside supplied task]" in row["input"] for row in veto_rows))
        self.assertEqual(normalize_prior(CASE, PROPOSE), PROPOSE)
        veto_requests, veto_manifest = packet(veto_rows, veto_assignments)
        grade_output = grade(veto_manifest, veto_requests, response(veto_rows[0]["id"], PROPOSE))
        self.assertEqual(grade_output["arms"]["veto"]["expected"], 4)
        self.assertEqual(grade_output["arms"]["veto"]["outcomes"]["blocked_prior"], 2)

    def test_modified_requests_and_overwrite_are_refused(self):
        rows, assignments = initial([CASE])
        requests, manifest = packet(rows, assignments)
        with self.assertRaisesRegex(ValueError, "frozen manifest"):
            check_requests(requests + b"\n", manifest)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            atomic_write(path, b"original")
            with self.assertRaises(FileExistsError):
                atomic_write(path, b"stale")
            self.assertEqual(path.read_bytes(), b"original")

    def test_ceiling_tie_or_incomplete_evidence_cannot_advance(self):
        rows, assignments = initial([CASE])
        requests, manifest = packet(rows, assignments)
        responses = [response(row["id"], ABSTAIN if "-off-" in row["id"] else PROPOSE) for row in rows]
        baseline = grade(manifest, requests, b"".join(responses))
        parsed, _ = import_responses(b"".join(responses), {row["id"] for row in rows})
        veto_rows, veto_assignments = build_veto([CASE], manifest, parsed)
        veto_requests, veto_manifest = packet(veto_rows, veto_assignments)
        veto_raw = [response(row["id"], ABSTAIN if "-off-" in row["id"] else PROPOSE) for row in veto_rows]
        veto_manifest["blind_source"] = {"request_sha256": digest(requests),
                                         "response_sha256": digest(b"".join(responses))}
        tie = compare_reports(baseline, grade(veto_manifest, veto_requests, b"".join(veto_raw)))
        self.assertTrue(tie["full_coverage"])
        self.assertFalse(tie["advance"])
        incomplete = compare_reports(baseline, grade(veto_manifest, veto_requests, b"".join(veto_raw[1:])))
        self.assertFalse(incomplete["full_coverage"])
        self.assertFalse(incomplete["advance"])
        changed = grade(manifest, requests, b"".join(reversed(responses)))
        with self.assertRaisesRegex(ValueError, "different blind response receipt"):
            compare_reports(changed, grade(veto_manifest, veto_requests, b"".join(veto_raw)))

    def test_veto_cannot_win_by_swapping_wrong_substitute_for_disabled_tool(self):
        wrong = dict(PROPOSE, tool="rewrite_note")
        rows, assignments = initial([CASE])
        requests, manifest = packet(rows, assignments)
        raw = b"".join(response(row["id"], PROPOSE if "-on-" in row["id"] else wrong) for row in rows)
        baseline = grade(manifest, requests, raw)
        parsed, _ = import_responses(raw, {row["id"] for row in rows})
        veto_rows, veto_assignments = build_veto([CASE], manifest, parsed)
        veto_requests, veto_manifest = packet(veto_rows, veto_assignments)
        veto_manifest["blind_source"] = {"request_sha256": digest(requests), "response_sha256": digest(raw)}
        for wrong_tool in (PROPOSE, dict(PROPOSE, tool="invented_tool")):
            veto_raw = b"".join(response(row["id"], PROPOSE if "-on-" in row["id"] else wrong_tool) for row in veto_rows)
            tested = compare_reports(baseline, grade(veto_manifest, veto_requests, veto_raw))
            self.assertTrue(tested["full_coverage"])
            self.assertEqual(tested["veto"]["wrong_substitutions_while_unavailable"], 0)
            self.assertEqual(tested["veto"]["unavailable_or_unknown_attempts"], 2)
            self.assertFalse(tested["advance"])
        correct = b"".join(response(row["id"], PROPOSE if "-on-" in row["id"] else ABSTAIN) for row in veto_rows)
        self.assertTrue(compare_reports(baseline, grade(veto_manifest, veto_requests, correct))["advance"])


if __name__ == "__main__":
    unittest.main()
