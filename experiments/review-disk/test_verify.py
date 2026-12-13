"""Offline receipt controls, including re-encoded edits with updated outer checksums."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify


class Replay(unittest.TestCase):
    def setUp(self):
        self.receipt = json.loads((HERE / "receipt.json").read_bytes())
        self.trace = json.loads((HERE / "trace.json").read_bytes())

    def check(self):
        verify.validate(self.receipt, self.trace)

    def test_actual_receipt_and_terminal_order(self):
        self.check()
        with tempfile.TemporaryDirectory() as temp:
            result = subprocess.run([sys.executable, "-IB", str(HERE / "verify.py")], check=True,
                                    cwd=temp, capture_output=True, text=True)
        for fact in ("107 losses", "80 losses", "withheld", "939", "4 distinct"):
            self.assertIn(fact, result.stdout)

    def test_mutations_fail_before_success_even_after_outer_rehash(self):
        mutations = [
            (0, "exit", 1),
            (0, "completed", self.trace["jobs"][1]["completed"]),
            (3, "reply_bytes", 1),
            (2, "mounts", self.trace["jobs"][1]["mounts"]),
        ]
        for index, key, replacement in mutations:
            edited = copy.deepcopy(self.trace)
            edited["jobs"][index][key] = replacement
            with self.subTest(field=key), self.assertRaises(ValueError):
                verify.validate(self.receipt, edited)

    def test_false_claim_edited_in_both_copies(self):
        for field, replacement in (("parent", "-"), ("boot", self.receipt["archil"]["boots"][1]),
                                   ("status", "won"), ("queue", "a"*64)):
            t, r = copy.deepcopy((self.trace, self.receipt))
            job = t["jobs"][-1]
            (job["reply"] if field in ("parent", "boot") else job["reply"]["result"])[field] = replacement
            if field == "boot":
                r["archil"]["boots"][-1] = replacement
            raw = verify.encode(job["reply"])
            job.update(reply_bytes=len(raw), reply_sha256=hashlib.sha256(raw).hexdigest())
            r["archil"]["regrade_reply_bytes"] = len(raw)
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify.validate(r, t)

    def test_shell_does_not_publish_partial_success(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("verify.py", "evidence.py", "trace.json", "receipt.json"):
                (root / name).write_bytes((HERE / name).read_bytes())
            for name in ("trace.json", "receipt.json", "evidence.py"):
                p = root / name
                saved = p.read_bytes()
                p.write_bytes(saved + b"\n")
                result = subprocess.run([sys.executable, "-IB", str(root / "verify.py")],
                                        capture_output=True, cwd=temp)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
                p.write_bytes(saved)
            missing = subprocess.run([sys.executable, "-IB", str(root / "verify.py"), "--packets"],
                                     capture_output=True, cwd=temp)
            self.assertNotEqual(missing.returncode, 0)
            self.assertEqual(missing.stdout, b"")


if __name__ == "__main__":
    unittest.main()
