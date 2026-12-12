import json
import unittest

from proposals import decode, schema, expected


class Contract(unittest.TestCase):
    def test_the_entire_walk_must_be_valid_before_replay(self):
        one = {"steps": [{"event": "enter", "expect": ["open_yaml"]}]}
        self.assertEqual(decode(json.dumps(one)), one["steps"])
        self.assertFalse(schema()["additionalProperties"])
        for value in [
            '{"steps":[],"steps":[{"event":"down","expect":[]}]}',
            '{"steps":[{"event":"down","expect":[],"event":"enter"}]}',
            '{"steps":[{"event":"enter","expect":[]}],"cmd":"foo"}',
            '{"steps":[{"event":"down","expect":[]},{"event":"quit","expect":[]}]}',
            '{"steps":[{"event":"enter","expect":["open_yaml"]},{"event":"enter","expect":[]}]}',
            '{"steps":[{"event":"new","expect":[]},{"event":"tab","expect":[]}]}',
            '{"steps":[{"event":"enter","expect":["open_yaml","open_yaml"]}]}',
            '{"steps":[{"event":"down","expect":["exec"]}]}',
            '{"steps":[{"event":"down","expect":"open_yaml"}]}',
            '{"steps":[{"event":"down","expect":null}]}',
            '{"steps":[{"event":"down","expect":[]}]} command',
            json.dumps({"steps": one["steps"] * 17}),
            " " * 16385 + json.dumps(one),
        ]:
            with self.subTest(value=value[:100]), self.assertRaises(ValueError):
                decode(value)

    def test_drop_hidden_focus_and_keep_visible_identity_after_an_arrival(self):
        events = ["down", "tab", "arrive", "tab", "enter", "back", "new",
                  "timeout", "back", "enter", "back", "tab", "slow", "tab"]
        facts = expected(events)
        self.assertIn("focus_alpha", facts[3])
        self.assertIn("beta_first", facts[3])
        self.assertIn("open_alpha", facts[4])
        self.assertTrue({"empty", "warning_on", "hint_yaml", "focus_yaml"} <= facts[8])
        self.assertIn("open_yaml", facts[9])
        self.assertTrue({"warning_off", "beta_first", "focus_yaml"} <= facts[13])

    def test_only_unique_completed_answers_are_replayed(self):
        from proposals import responses
        payload = json.dumps({"steps": [{"event": "enter", "expect": ["open_yaml"]}]})

        def line(name, status="completed", text=payload):
            return json.dumps(dict(id=name, status=status, text=text, other=123))

        rows = [line("b"), line("a", "failed"), line("c"), line("c"), line("e", text="bad")]
        out = responses(rows, ["a", "b", "c", "d", "e"])
        self.assertEqual([out[k]["status"] for k in "abcde"],
                         ["failed", "completed", "duplicate", "missing", "invalid"])
        self.assertEqual([k for k, v in out.items() if "steps" in v], ["b"])
        for bad in [[line("z")], ["{}"], ["no"], ['{"id":"a","id":"b"}']]:
            with self.assertRaises(ValueError):
                responses(bad, ["a"])
