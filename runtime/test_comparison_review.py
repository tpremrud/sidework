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
