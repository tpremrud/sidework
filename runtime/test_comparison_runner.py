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

    def test_reject_links_in_project_path_and_manifest(self):
        self.load()
        with tempfile.TemporaryDirectory() as temp:
            alias = Path(temp) / "alias"
            alias.symlink_to(self.root.parent, target_is_directory=True)
            with self.assertRaises(ValueError):
                runner.load_recipe(alias / self.root.name / self.path.name)
            copy = self.path.rename(self.root / "original")
            self.path.symlink_to(copy)
            with self.assertRaises(ValueError):
                runner.load_recipe(self.path)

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

    def test_independent_grader_with_full_labels(self):
        code = b"""
import json, sys
assert sys.argv == ['grade.py', 'cases.json', 'labels.json', 'output.json', 'strict']
cases, labels, output = [json.load(open(path)) for path in sys.argv[1:4]]
assert labels['unused'] == 42
rows = []
for case in cases['cases']:
    key = case['id']
    rows.append(dict(id=key, expected=str(labels[key]), actual=str(output[key]),
                     ok=labels[key] == output[key], detail='checked', severity=1))
print(json.dumps(dict(rows=rows, metrics={'Exact': sum(r['ok'] for r in rows), 'nDCG@10': 0.6})))
"""
        result = runner.grade(code, self.inputs, self.labels, self.output, "strict")
        self.assertEqual(result["metrics"], {"Exact": 1, "nDCG@10": 0.6})
        self.assertEqual(result["rows"][1], dict(id="b", ok=False, expected="3",
                                                actual="2", detail="checked", severity=1))

    def test_grade_rechecks_saved_data_before_running(self):
        for labels, output, rule in [(b'{"a":1}', self.output, "strict"),
                                     (self.labels, b'{"a":1,"a":2,"b":2}', "strict"),
                                     (self.labels, b'{"a":1,"c":2}', "strict"),
                                     (self.labels, self.output, "a; exit")]:
            with self.assertRaises(ValueError):
                runner.grade(b"raise AssertionError", self.inputs, labels, output, rule)

    def test_reject_unusable_grades(self):
        a = dict(id="a", ok=True, expected="é", actual="é", detail="same")
        b = dict(a, id="b")
        good = dict(metrics={"Score": 1}, rows=[a, b])
        for result in [dict(good, metrics=m) for m in [
                {}, {"OK": True}, {"Sum": float("inf")}, {"Score": "1"}, {"\n": 3}]] + [
                dict(good, rows=rows) for rows in [
                    [a], [a, a], [a, dict(b, id="c")], [a, dict(b, ok=1)],
                    [a, {"id": "b", "ok": False}], [a, dict(b, expected=2)],
                    [a, dict(b, detail="x" * 2048)], [a, dict(b, extra=["\x1b[2J"])]]]:
            code = f"print({json.dumps(result)!r})".encode()
            with self.subTest(result=result), self.assertRaises(ValueError):
                runner.grade(code, self.inputs, self.labels, self.output, "exact")


if __name__ == "__main__":
    unittest.main()
