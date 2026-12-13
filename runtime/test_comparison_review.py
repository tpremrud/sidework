"""Saved comparisons retain their identities under the new read-only views."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent


class SavedResult(unittest.TestCase):
    def test_remote_actions_require_the_matching_open_series(self):
        import comparison_repair as repair
        from test_comparison_archil import Operator

        operator = Operator()
        operator.setUp()
        self.addCleanup(operator.doCleanups)
        run = "f" * 32
        plan = {**operator.plan, "backend": "archil"}
        self.assertEqual(repair.available_phases(plan, run), [])
        with operator.ledger.update() as state:
            state["claimed"]["compare"] = {"run": run}
        self.assertEqual(repair.available_phases(plan, run), ["regrade", "revise"])
        self.assertEqual(repair.available_phases(plan, "e" * 32), [])
        self.assertEqual(repair.available_phases(dict(plan, parent=run), run), [])
        with operator.ledger.update() as state:
            state["claimed"]["revise"] = {"run": run}
        self.assertEqual(repair.available_phases(plan, run), ["regrade"])
        with operator.ledger.update() as state:
            state["closed"] = True
        self.assertEqual(repair.available_phases(plan, run), [])

    def test_original_cli_receipt_opens_in_review(self):
        with tempfile.TemporaryDirectory() as root:

            def cli(*args, program="compare.py"):
                return json.loads(
                    subprocess.check_output(
                        [sys.executable, "-IB", HERE / program, *args],
                        timeout=10,
                        env={
                            "SIDEWORK_DATA_DIR": root,
                            "PATH": os.defpath,
                            "HOME": root,
                        },
                    )
                )

            project = HERE.parent / "examples/compare/ci/comparison.json"
            plan = cli("preview", project)
            run = cli("run", project, "--digest", plan["digest"], "--key", "c" * 32)[
                "run"
            ]
            for _ in range(60):
                original = cli("show", run)
                if original["status"] == "complete":
                    break
                time.sleep(0.03)
            self.assertEqual(original["status"], "complete")
            result = cli("show", run, program="comparison_review.py")
            self.assertEqual(result["policy"]["verdict"], "Hold")
            self.assertEqual(result["receipt"], original["receipt"])
            self.assertEqual(result["rows"], original["rows"])
            self.assertEqual(result["repairs"], [])
            self.assertEqual(
                cli("list", program="comparison_review.py")["runs"][0]["run"], run
            )
            self.assertEqual(original, cli("show", run))
