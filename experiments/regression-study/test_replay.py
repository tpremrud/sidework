import unittest

from pane import at_edge, replay, SIZES


class TerminalChecks(unittest.TestCase):
    def test_history_controls(self):
        events = ["down", "new", "timeout", "back", "enter", "fail",
                  "back", "tab", "slow", "tab", "enter"]
        for revision, focus, label, opened, warning in [
            ("0c18cdd", "none", "result", "alpha", True),
            ("bb4d7e1", "yaml", "yaml", "yaml", True),
            ("354d48e", "yaml", "yaml", "yaml", False),
        ]:
            for width in SIZES:
                with self.subTest(revision=revision, width=width):
                    result = replay(revision, width, events)
                    failed, target, returned = [result["steps"][i] for i in (3, 4, 9)]
                    self.assertEqual((failed["focus"], failed["label"]), (focus, label))
                    self.assertTrue(failed["warning"])
                    self.assertEqual(failed["reads"], ["list timeout"])
                    self.assertEqual(target["opened"], opened)
                    self.assertEqual(target["reads"], ["show alpha"] if opened == "alpha" else [])
                    self.assertEqual(returned["reads"], ["list slow"])
                    self.assertIn("Alpha sample", returned["frame"])
                    self.assertEqual(returned["warning"], warning)
                    self.assertTrue(result["intact"])
                    self.assertFalse(result["blocked"])
                    self.assertFalse(result["leak"])
                    self.assertEqual(result["exit"], 0)
                    self.assertTrue(result["released"])

    def test_failed_list_drops_selection_and_recovery_clears_warning(self):
        steps = ["down", "new", "fail", "back", "enter", "back", "tab", "heal", "tab"]
        trace = replay("354d48e", 34, steps)
        failed, opened, *_, recovered = trace["steps"][3:]
        self.assertTrue(failed["warning"])
        self.assertEqual((failed["focus"], failed["label"]), ("yaml", "yaml"))
        self.assertEqual((opened["opened"], opened["reads"]), ("yaml", []))
        self.assertIn("aaaaaa", recovered["frame"])
        self.assertFalse(recovered["warning"])
        self.assertEqual(trace["blocked"], [])
        self.assertFalse(trace["leak"])

    def test_only_keys_at_a_list_edge_can_leave_the_view_unchanged(self):
        frame = "Saved runs\n› Choose YAML\nAlpha sample\n  aaaaaa  date\nEnter Choose YAML"
        self.assertTrue(at_edge(frame, b"k"))
        self.assertFalse(at_edge(frame, b"j"))
        self.assertFalse(at_edge(frame, b"\r"))
        self.assertFalse(at_edge(frame.replace("› ", ""), b"k"))

    def test_newer_arrival_cannot_move_the_selected_target(self):
        events = ["up", "down", "tab", "arrive", "tab", "down", "enter", "back", "up", "enter"]
        steps = replay("354d48e", 34, events)["steps"]
        self.assertEqual(steps[0]["focus"], "yaml")
        self.assertEqual(steps[4]["rows"], ["beta", "alpha"])
        self.assertEqual(steps[4]["focus"], "alpha")
        self.assertEqual(steps[6]["reads"], ["show alpha"])
        self.assertEqual(steps[6]["opened"], "alpha")
        self.assertEqual(steps[-1]["reads"], ["show beta"])
        self.assertEqual(steps[-1]["opened"], "beta")

    def test_returns_to_the_same_record(self):
        trace = replay("354d48e", 34, ["down", "enter", "back", "tab", "tab", "enter"])
        self.assertEqual(trace["exit"], 0)
        self.assertTrue(trace["intact"])
        self.assertFalse(trace["leak"])
        self.assertEqual(trace["blocked"], [])
        self.assertEqual(trace["steps"][-2]["label"], "result")
        self.assertEqual(trace["steps"][-1]["opened"], "alpha")
        self.assertEqual(trace["steps"][-1]["reads"], ["show alpha"])


if __name__ == "__main__":
    unittest.main()
