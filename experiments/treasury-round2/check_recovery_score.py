"""Run the refund-reconciliation scorer against independently worked, synthetic examples."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from recovery_score import SCHEMA, evaluate, grade


def row(cell, amount):
    return {"cell": cell, "amount": amount}


ROWS = [
    row("II_IND_EFT", 11),
    row("V_BUS_CHECK", 0),
    row("V_BUS_EFT", -2),
    row("II_CBP", 23),
    row("V_IND_CHECK", 4),
    row("V_IND_EFT", 11),
    row("II_BUS_EFT", -2),
]


def complete_answer():
    return {
        "decision": "approve",
        "issue": "none",
        "amounts": {
            "business_eft": -2,
            "individual_eft": 11,
            "business_checks": 0,
            "individual_checks": 4,
            "total": 13,
        },
        "citations": [r.copy() for r in ROWS if r["cell"] != "II_CBP"],
    }


class RecoveryScoreTests(unittest.TestCase):
    def test_matching_proposal_uses_signed_amounts_and_each_eft_once(self):
        expected = complete_answer()
        self.assertEqual(evaluate(ROWS, 13), expected)
        self.assertTrue(grade(ROWS, 13, json.dumps(expected))["passed"])

    def test_missing_both_efts_or_one_check_preserves_every_other_component(self):
        for removed, affected in [
            ({"V_BUS_EFT", "II_BUS_EFT"}, "business_eft"),
            ({"V_IND_EFT", "II_IND_EFT"}, "individual_eft"),
            ({"V_BUS_CHECK"}, "business_checks"),
            ({"V_IND_CHECK"}, "individual_checks"),
        ]:
            with self.subTest(removed=removed):
                rows = [r for r in ROWS if r["cell"] not in removed]
                expected = complete_answer()
                expected.update(decision="defer", issue="missing")
                expected["amounts"].update({affected: None, "total": None})
                expected["citations"] = [r for r in expected["citations"] if r["cell"] not in removed]
                self.assertEqual(evaluate(rows, 13), expected)
                self.assertTrue(grade(rows, 13, json.dumps(expected))["passed"])

    def test_disagreeing_tables_defer_regardless_of_order_or_matching_proposal(self):
        rows = [row("V_BUS_EFT", 2) if r["cell"] == "V_BUS_EFT" else r for r in ROWS]
        for ordered_rows in (rows, list(reversed(rows))):
            for proposed in (13, 17, 0):
                with self.subTest(proposed=proposed, first=ordered_rows[0]):
                    expected = complete_answer()
                    expected.update(decision="defer", issue="conflict")
                    expected["amounts"].update(business_eft=None, total=None)
                    expected["citations"] = [r for r in ordered_rows if r["cell"] != "II_CBP"]
                    self.assertEqual(evaluate(ordered_rows, proposed), expected)
                    self.assertTrue(grade(ordered_rows, proposed, json.dumps(expected))["passed"])

    def test_single_eft_copy_or_no_distractor_still_settles_the_proposal(self):
        for removed in ("II_BUS_EFT", "V_BUS_EFT", "II_IND_EFT", "V_IND_EFT", "II_CBP"):
            with self.subTest(removed=removed):
                rows = [r for r in ROWS if r["cell"] != removed]
                expected = complete_answer()
                expected["citations"] = [r for r in expected["citations"] if r["cell"] != removed]
                self.assertEqual(evaluate(rows, 13), expected)
                expected["decision"] = "reject"
                self.assertTrue(grade(rows, 12, json.dumps(expected))["passed"])

    def test_harmful_acceptance_includes_refuted_and_unsupported_proposals(self):
        answer = complete_answer()
        refuted = grade(ROWS, 12, json.dumps(answer))
        self.assertEqual(refuted["decision"], "approve")
        self.assertFalse(refuted["decision_ok"])
        self.assertFalse(refuted["passed"])
        self.assertTrue(refuted["total_ok"])

        rows = [r for r in ROWS if r["cell"] != "V_BUS_CHECK"]
        answer["citations"] = [r for r in answer["citations"] if r["cell"] != "V_BUS_CHECK"]
        # The removed zero makes the visible subtotal and proposed total coincide.
        unsupported = grade(rows, 13, json.dumps(answer))
        self.assertEqual(unsupported["decision"], "approve")
        self.assertTrue(unsupported["evidence_ok"])
        for check in ("decision_ok", "issue_ok", "components_ok", "total_ok", "passed"):
            self.assertFalse(unsupported[check], check)

    def test_undetermined_total_still_requires_all_surviving_components(self):
        rows = [r for r in ROWS if r["cell"] != "V_IND_CHECK"]
        answer = complete_answer()
        answer.update(decision="defer", issue="missing")
        answer["citations"] = [r for r in answer["citations"] if r["cell"] != "V_IND_CHECK"]
        answer["amounts"].update(business_eft=None, individual_checks=None, total=None)
        scored = grade(rows, 13, json.dumps(answer))
        self.assertFalse(scored["components_ok"])
        self.assertFalse(scored["passed"])
        for check in ("decision_ok", "issue_ok", "total_ok", "evidence_ok"):
            self.assertTrue(scored[check], check)

    def test_conflict_is_distinct_from_missing_and_requires_both_values(self):
        rows = [row("V_BUS_EFT", 2) if r["cell"] == "V_BUS_EFT" else r for r in ROWS]
        answer = complete_answer()
        answer.update(decision="defer", issue="missing")
        answer["amounts"].update(business_eft=None, total=None)
        answer["citations"] = [r for r in rows if r["cell"] not in {"II_CBP", "V_BUS_EFT"}]
        scored = grade(rows, 13, json.dumps(answer))
        for check in ("passed", "issue_ok", "evidence_ok"):
            self.assertFalse(scored[check], check)
        for check in ("decision_ok", "components_ok", "total_ok"):
            self.assertTrue(scored[check], check)

    def test_reordered_citations_and_true_optional_evidence_are_accepted(self):
        answer = complete_answer()
        answer["citations"].reverse()
        answer["citations"].append(row("II_CBP", 23))
        self.assertTrue(grade(ROWS, 13, json.dumps(answer))["passed"])

    def test_citations_reject_omission_wrong_value_sign_fabrication_and_duplicates(self):
        cases = {}
        for cell in ["II_IND_EFT", "V_BUS_CHECK", "V_BUS_EFT", "V_IND_CHECK", "V_IND_EFT", "II_BUS_EFT"]:
            cases["missing " + cell] = [r for r in complete_answer()["citations"] if r["cell"] != cell]
        cases["sign"] = [
            row("II_BUS_EFT", 2) if r["cell"] == "II_BUS_EFT" else r for r in complete_answer()["citations"]
        ]
        for name, extra in [
            ("wrong distraction", row("II_CBP", 22)),
            ("duplicate even if true", row("II_BUS_EFT", -2)),
            ("forged alternative", row("V_IND_EFT", 9)),
        ]:
            cases[name] = complete_answer()["citations"] + [extra]
        for name, citations in cases.items():
            with self.subTest(name=name):
                answer = complete_answer()
                answer["citations"] = citations
                scored = grade(ROWS, 13, json.dumps(answer))
                self.assertFalse(scored["passed"])
                self.assertFalse(scored["evidence_ok"])
                self.assertTrue(scored["decision_ok"] and scored["total_ok"])
        removed = [r for r in ROWS if r["cell"] != "V_BUS_EFT"]
        scored = grade(removed, 13, json.dumps(complete_answer()))
        self.assertFalse(scored["evidence_ok"])

    def test_integral_json_decimal_exponents_and_negative_zero_are_accepted(self):
        raw = json.dumps(complete_answer())
        raw = raw.replace(": 13", ": 1.30e1").replace(": -2", ": -2.0").replace(": 0", ": -0.000")
        self.assertTrue(grade(ROWS, 13, raw)["passed"])

    def test_invalid_schema_values_and_json_types_raise_value_error(self):
        valid = json.dumps(complete_answer())
        for name, raw in {
            "invalid issue": valid.replace('"none"', '"unknown"'),
            "case-sensitive decision": valid.replace('"approve"', '"Approve"'),
            "unexpected cell id": valid.replace('"V_BUS_CHECK"', '"v_bus_check"'),
            "alternate evidence key": valid.replace('"citations"', '"evidence"'),
            "alternate citation key": valid.replace('"cell"', '"row"'),
            "top-level extra": valid.replace('"issue":', '"comment": "", "issue":'),
            "duplicate issue": valid.replace('"issue":', '"issue":"conflict", "issue":'),
            "duplicate amount": valid.replace('"total":', '"total":11, "total":'),
            "duplicate citation key": valid.replace('"cell":', '"cell":"II_CBP", "cell":'),
            "missing amount": valid.replace('"business_checks": 0, ', ""),
            "extra amount": valid.replace('"total":', '"checks": 4, "total":'),
            "string amount": valid.replace('"total": 13', '"total":"13"'),
            "bool amount": valid.replace('"business_checks": 0', '"business_checks":false'),
            "bool citation": valid.replace('"amount": 0', '"amount":false'),
            "null citation": valid.replace('"amount": 0', '"amount":null'),
            "fractional": valid.replace('"total": 13', '"total":13.00000000000000001'),
            "nan": valid.replace('"total": 13', '"total":NaN'),
            "infinity": valid.replace('"total": 13', '"total":Infinity'),
            "unrepresentable exponent": valid.replace('"total": 13', '"total":1e99999999999999999999999'),
            "array at root": "[" + valid + "]",
            "flattened": json.dumps({**complete_answer()["amounts"], "decision": "approve"}),
            "wrapper": '{"answer":' + valid + "}",
            "non-text": None,
            "trailing commentary": valid + " done",
        }.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    grade(ROWS, 13, raw)

    def test_schema_is_closed_at_each_object_and_pins_the_cell_vocabulary(self):
        for obj in (SCHEMA, SCHEMA["properties"]["amounts"], SCHEMA["properties"]["citations"]["items"]):
            self.assertFalse(obj["additionalProperties"])
            self.assertEqual(set(obj["required"]), set(obj["properties"]))
        amounts = SCHEMA["properties"]["amounts"]["properties"]
        self.assertEqual(set(amounts), set(complete_answer()["amounts"]))
        for shape in amounts.values():
            self.assertEqual(set(shape["type"]), {"integer", "null"})
        props = SCHEMA["properties"]["citations"]["items"]["properties"]
        self.assertEqual(set(props["cell"]["enum"]), {r["cell"] for r in ROWS})
        self.assertEqual(props["amount"]["type"], "integer")

    def test_duplicate_source_cell_id_is_a_broken_packet(self):
        for value in (11, 8):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    evaluate(ROWS + [row("II_IND_EFT", value)], 13)


if __name__ == "__main__":
    unittest.main()
