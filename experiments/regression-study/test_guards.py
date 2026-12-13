import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from fixture import CANARY
from pane import HERE, stage


class Isolation(unittest.TestCase):
    def test_dispatch_is_denied_and_only_a_synthetic_error_can_leave_the_double(self):
        with tempfile.TemporaryDirectory() as folder:
            home = stage(Path(folder).resolve(), "354d48e")
            env = {"HOME": str(home), "PATH": str(home)}
            blocked = subprocess.run([home / "read", "-B", "sidework.py", "experiment", "resume", "alpha"],
                                     env=env, capture_output=True, text=True, timeout=4)
            self.assertEqual(blocked.returncode, 1)
            self.assertEqual(json.loads(blocked.stdout), {"error": CANARY})
            self.assertEqual((home / "audit").read_text(), "blocked\n")
            self.assertEqual(list((home / "data").iterdir()), [])

    def test_only_the_fixture_process_can_run(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            env = {"HOME": str(home), "PATH": str(home)}
            result = subprocess.run([shutil.which("node"), "--require", HERE / "guard.cjs", "-e",
                                     "require('node:child_process').execFile('unlisted', [], {}, () => {})"],
                                    env=env, capture_output=True, timeout=4)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((home / "audit").read_text(), "blocked\n")
