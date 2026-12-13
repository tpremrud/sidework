import unittest

from proof_desk import reference, replay, FAULTS


class ProofDesk(unittest.TestCase):
    def test_manual_examples_and_clean_fixture_agree(self):
        examples = [
            ("arrival", {"focus_a", "list", "marks_0", "unmarked"}),
            ("next ask reply", {"focus_b", "preview_b", "marks_0", "unmarked"}),
            ("ask leave reply", {"focus_a", "list", "marks_0", "unmarked"}),
            ("ask ask reply", {"focus_a", "waiting", "marks_0", "unmarked"}),
            ("ask reply mark mark", {"focus_a", "preview_a", "marks_1", "marked"}),
            ("ask reply mark revise", {"focus_a", "list", "marks_1", "unmarked"}),
            ("ask reply mark reopen", {"focus_a", "list", "marks_1", "marked"}),
            ("ask reply mark revise ask reply mark", {"focus_a", "preview_a", "marks_2", "marked"}),
            ("ask next ask reply reply", {"focus_b", "preview_b", "marks_0", "unmarked"}),
            ("arrival prev ask reply mark", {"focus_c", "preview_c", "marks_1", "marked"}),
        ]
        for steps, facts in examples:
            with self.subTest(steps=steps):
                self.assertEqual(reference(steps.split())[-1], facts)
                self.assertEqual(replay(steps.split(), "clean")[-1], facts)

    def test_each_mechanism_has_an_isolated_trigger(self):
        cases = {"position": "arrival", "late": "ask leave reply",
                 "stale": "ask reply revise", "duplicate": "ask reply mark mark"}
        for fault, walk in cases.items():
            expected = reference(walk.split())
            self.assertEqual([f for f in FAULTS if replay(walk.split(), f) != expected], [fault])

    def test_every_short_sequence_matches_the_reference_on_the_clean_desk(self):
        from itertools import product
        from proof_desk import EVENTS
        for walk in product(EVENTS, repeat=4):
            self.assertEqual(reference(walk), replay(walk, "clean"), walk)

    def test_no_credit_for_unchecked_bugs_or_false_alarms(self):
        from proof_study import score
        walk = [{"event": "arrival", "expect": []}]
        self.assertEqual(score(walk)["exposed"], ["position"])
        self.assertEqual(score(walk)["hits"], [])
        walk[0]["expect"] = ["focus_a"]
        self.assertEqual(score(walk)["hits"], ["position"])
        walk[0]["expect"].append("preview_b")
        self.assertEqual(score(walk)["false_alarms"], ["1:preview_b"])
        self.assertFalse(score(walk)["qualifies"])

    def test_fixed_controls_match_their_separate_contract(self):
        import json
        from proof_study import controls, decode_desk, score
        for name, sequence in controls().items():
            proposal = decode_desk(json.dumps({"steps": sequence}))
            outcome = score(proposal)
            self.assertEqual(outcome["false_alarms"], [])
            self.assertEqual(outcome["qualifies"], name == "informed")
        for invalid in [dict(event="enter", expect=[]), dict(event="ask", expect=["open_alpha"])]:
            with self.assertRaises(ValueError):
                decode_desk(json.dumps({"steps": [invalid]}))
