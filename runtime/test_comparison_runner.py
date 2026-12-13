import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import comparison_runner as runner


class Recipe(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="comparison with spaces ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "comparison.json"
        self.config = dict(schema=1, name="Rank", rules=["exact", "strict"],
                           cases="cases.json.gz", references="labels.json.gz", grader="grade.py",
                           candidates=[dict(id=i, name=i.upper(), file=i + ".py") for i in "ab"])
        for name in ("grade.py", "a.py", "b.py"):
            (self.root / name).write_bytes(b"pass")
        self.data = dict(context={"shared": 1}, cases=[dict(id=i, title=i) for i in "xyz"])
        self.raw = json.dumps(self.data).encode()
        (self.root / "cases.json.gz").write_bytes(gzip.compress(self.raw))
        (self.root / "labels.json.gz").write_bytes(gzip.compress(b'{"x":1,"y":2,"z":3}'))

    def load(self):
        self.path.write_text(json.dumps(self.config))
        return runner.load_recipe(self.path)

    def test_frozen_inputs(self):
        r = self.load()
        self.assertEqual(r["config"], self.config)
        self.assertEqual(r["cases"], self.data["cases"])
        self.assertEqual(set(r["files"]), {"cases.json.gz", "labels.json.gz", "a.py", "b.py", "grade.py"})
        self.assertEqual(r["hashes"]["cases.json.gz"], hashlib.sha256(self.raw).hexdigest())
        (self.root / "cases.json.gz").write_bytes(gzip.compress(self.raw, mtime=10))
        self.assertEqual(r["digest"], self.load()["digest"])
        self.config["rules"].reverse()
        changed = self.load()["digest"]
        self.assertNotEqual(r["digest"], changed)
        (self.root / "a.py").write_bytes(b"pass\n")
        self.assertNotEqual(changed, self.load()["digest"])
        self.assertEqual(runner.case_bytes(r), self.raw)
        self.assertEqual(json.loads(runner.case_bytes(r, iter("zx"))),
                         {"cases": self.data["cases"][::2], "context": {"shared": 1}})

    def test_reject_bad_manifest_and_links(self):
        for key, bad in [("grader", "../grade.py"), ("references", "/labels.json"),
                         ("rules", ["x", "x"]), ("schema", True), ("cases", "comparison.json"),
                         ("candidates", self.config["candidates"] * 2)]:
            old = self.config[key]
            self.config[key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.load()
            self.config[key] = old
        (self.root / "a.py").unlink()
        (self.root / "a.py").symlink_to("b.py")
        with self.assertRaises(ValueError):
            self.load()

    def test_reject_ambiguous_inputs(self):
        recipe = self.load()
        for ids in [[], ["x", "x"], ["unknown"]]:
            with self.assertRaises(ValueError):
                runner.case_bytes(recipe, ids)
        for raw in [b"bad gzip", gzip.compress(self.raw.replace(b'"y"', b'"x"')),
                    gzip.compress(self.raw.replace(b'"x"', b'"../x"')),
                    gzip.compress(self.raw.replace(b'"x"', b'"missing"'))]:
            (self.root / "cases.json.gz").write_bytes(raw)
            with self.assertRaises(ValueError):
                self.load()


class Scripts(unittest.TestCase):
    inputs = b'{"cases":[{"id":"a","title":"One"},{"id":"b","title":"Two"}]}'
    output = b'{"a":1,"b":2}\n'
    labels = b'{"a":1,"b":3,"unused":42}'

    @patch.dict("os.environ", COMPARISON_SENTINEL="private")
    def test_candidate_gets_only_public_input_and_keeps_raw_bytes(self):
        code = b"""
import os, sys, json
assert sys.flags.isolated and sys.dont_write_bytecode
assert sys.argv == ['candidate.py', 'cases.json']
assert set(os.listdir()) == {'candidate.py', 'cases.json'}
assert 'COMPARISON_SENTINEL' not in os.environ
assert len(json.load(open(sys.argv[1]))['cases']) == 2
print('{"a":1,"b":2}')
"""
        self.assertEqual(runner.execute(code, self.inputs), self.output)

    def test_reject_corrupt_replies(self):
        for reply in ['{}', '{"a":0}', '{"a":1,"b":2,"c":3}', '{"a":1,"a":2,"b":3}',
                      '{"a":{"x":1,"x":1},"b":2}', '{"a":0,"b":Infinity}',
                      '{"a":1e999,"b":0}', '{"a":0,"b":NaN}', '{"a":1,"b":2} log',
                      '{"a":1,"b":"\\udfff"}']:
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                runner.execute(f"print({reply!r})".encode(), self.inputs)

    def test_script_failures_are_bounded_and_private(self):
        with self.assertRaisesRegex(RuntimeError, "^Comparison script failed$"):
            runner.execute(b'raise Exception("private detail")', self.inputs)
        with patch.object(runner, "_TIMEOUT", 0.2), self.assertRaisesRegex(RuntimeError, "timed out"):
            runner.execute(b"import time; time.sleep(10)", self.inputs)
        with patch.object(runner, "_OUTPUT", 500), self.assertRaisesRegex(RuntimeError, "too large"):
            runner.execute(b"print('x'*100000)", self.inputs)
