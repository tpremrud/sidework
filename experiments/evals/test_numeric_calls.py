import unittest

from expanded_policies import bfcl_call


def decoded(question, types):
    args = {f"value{i}": {"type": kind} for i, kind in enumerate(types)}
    tools = [{"name": "measure", "description": "measure values",
              "parameters": {"properties": args, "required": list(args)}}]
    return bfcl_call({"question": question, "tools": tools}, {"numeric": True})


class TextToCall(unittest.TestCase):
    def test_sentence_terminal_period_keeps_integer(self):
        self.assertEqual(decoded("Measure 128 and 256.", ["integer", "integer"]),
                         [{"measure": {"value0": 128, "value1": 256}}])

    def test_decimals_and_signs(self):
        self.assertEqual(decoded("Measure -0.25, +.5 and -3.", ["float", "number", "integer"]),
                         [{"measure": {"value0": -0.25, "value1": 0.5, "value2": -3}}])

    def test_negative_scientific_notation_and_grouping(self):
        self.assertEqual(decoded("Measure -1.2e-3 and +1,024.", ["float", "integer"]),
                         [{"measure": {"value0": -0.0012, "value1": 1024}}])

    def test_fraction_is_not_silently_truncated_into_integer(self):
        self.assertEqual(decoded("Measure 2.5.", ["integer"]), [{"measure": {}}])

    def test_version_and_identifier_are_not_numbers(self):
        self.assertEqual(decoded("Measure v1.2 or item123.", ["float"]), [{"measure": {}}])


if __name__ == "__main__":
    unittest.main()
