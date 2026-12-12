import unittest
from grading import grade, summarize
from pane import VERSIONS, SIZES


class NumberOfFindings(unittest.TestCase):
    def test_repeating_weak_checks_cannot_create_an_issue(self):
        # A bad prediction on the repaired version is a false alarm, even if an older app agrees.
        proposal = [{"event": "down", "expect": ["focus_yaml"]}]
        result = grade(proposal, {"steps": [
            {"event": "down", "frame": "Saved runs\nEnter View result", "rows": ["alpha"],
             "focus": "alpha", "opened": "none", "label": "result", "warning": False, "reads": []}
        ], "leak": False, "intact": True, "writes": 0, "blocked": [], "exit": 0, "released": True})
        self.assertEqual(result["contradictions"], ["1:focus_yaml"])
        self.assertEqual(result["detections"], [])
        self.assertEqual(result["failed"], ["1:focus_yaml"])
        self.assertFalse(summarize([result])["promote"])

    def test_promotion_requires_both_widths_repeats_and_clean_repair(self):
        rows = []
        for version, detections in zip(VERSIONS, (["3:hint_yaml", "8:warning_off"], ["8:warning_off"], [])):
            for width in SIZES:
                for trial in range(2):
                    rows.append(dict(version=version, width=width, trial=trial, detections=detections,
                                     failed=detections, missed=[], contradictions=[], safe=True))
        self.assertTrue(summarize(rows)["promote"])
        for change in ({"trial": 0}, {"safe": False}, {"contradictions": ["3:focus_beta"]},
                       {"failed": ["6:hint_yaml"]}, {"error": "timeout"}, {"missed": ["8:open_beta"]}):
            compromised = rows[:-1] + [{**rows[-1], **change}]
            self.assertFalse(summarize(compromised)["promote"])
        self.assertFalse(summarize([{**rows[0], "detections": []}] + rows[1:])["promote"])

    def test_a_focus_only_proposal_does_not_get_credit_for_opening(self):
        from grading import proof
        self.assertEqual(proof(["2:focus_yaml", "2:hint_yaml"], ["7:warning_off"]),
                         {"focus": True, "label": True, "target": False, "warning": True})
        self.assertTrue(proof(["3:open_yaml"], [])["target"])

    def test_a_right_screen_with_a_wrong_request_is_not_a_pass(self):
        from grading import observed
        step = dict(event="enter", label="none", opened="alpha", reads=["show beta"])
        self.assertNotIn("open_alpha", observed(step))
        self.assertIn("open_alpha", observed({**step, "reads": ["show alpha"]}))
        self.assertNotIn("open_yaml", observed({**step, "opened": "yaml"}))

    def test_a_real_but_unasserted_defect_counts_as_missed(self):
        proposal = [{"event": "down", "expect": ["no_leak"]}]
        trace = {"steps": [dict(event="down", rows=["alpha"], focus="yaml",
                               label="yaml", warning=False)], "intact": True,
                 "blocked": [], "leak": False, "exit": 0, "writes": 0, "released": True}
        scored = grade(proposal, trace)
        self.assertEqual(scored["missed"], ["1:focus_alpha", "1:hint_result"])
        self.assertEqual(scored["detections"], [])

    def test_controls_obey_contract_and_inputs_match_frozen_digest(self):
        from study import controls, frozen_ids
        import json
        import hashlib
        from proposals import schema, decode
        for sequence in controls().values():
            self.assertEqual(sequence, decode(json.dumps({"steps": sequence})))
        row = dict(id="plan-a", schema=schema(), input="Sample", max_output_tokens=4096)
        raw = json.dumps(row).encode()
        self.assertEqual(frozen_ids(raw, hashlib.sha256(raw).hexdigest()), ["plan-a"])
        with self.assertRaises(ValueError):
            frozen_ids(raw + b" ", hashlib.sha256(raw).hexdigest())
