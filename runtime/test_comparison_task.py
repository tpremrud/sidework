import gzip
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

import comparison_task as task


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class MountedTask(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="offline task ' ")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "mounts"
        for name in ("tool", "input", "code", "output"):
            (self.root / name).mkdir(parents=True)
        for name in ("comparison_runner.py", "comparison_task.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.root / "tool" / name)
        cases = json.dumps(dict(context={"value": "é"},
                                cases=[dict(id=k, title=k) for k in "cab"])).encode()
        self.cases = self.root / "input/cases.json.gz"
        self.cases.write_bytes(gzip.compress(cases))
        # A trusted script can see attached absolute mounts even in a fresh cwd.
        code = (f"from pathlib import Path\nroot = Path({str(self.root)!r})\n" + """
import json, os
assert {p.name for p in Path.cwd().iterdir()} == {"cases.json", "candidate.py"}
assert "MARKER" not in os.environ
assert (root / "input/cases.json.gz").is_file()
assert not (root / "audit").exists()
assert not (root / "output/result.json").exists()
doc = json.loads(Path("cases.json").read_bytes())
print(json.dumps({r["id"]: doc["context"]["value"] for r in doc["cases"]}))
""").encode()
        (self.root / "code/candidate.py").write_bytes(code)
        self.spec = dict(action="run", input=sha(cases), code=sha(code), ids=[])
        self.result = self.root / "output/result.json"

    def invoke(self, spec, fail=False):
        command = task.command(spec)
        self.assertTrue(command.startswith("exec "))
        self.assertNotIn(str(self.root), command)
        args = shlex.split(command)
        self.assertEqual(args[-1], "/mnt/archil")
        self.assertEqual(command, shlex.join(args))
        args[-1] = str(self.root)
        result = subprocess.run(["/bin/sh", "-ec", shlex.join(args)], capture_output=True,
                                env={"PATH": os.environ["PATH"], "MARKER": "private"},
                                timeout=15)
        self.assertEqual(result.stderr, b"")
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")
            return
        self.assertEqual(result.returncode, 0)
        self.assertLessEqual(len(result.stdout), 16384)
        receipt = json.loads(result.stdout)
        self.assertRegex(receipt.pop("boot"), r"^[0-9a-f]{64}$")
        start, end = receipt.pop("started_ns"), receipt.pop("ended_ns")
        self.assertLess(10**18, start)
        self.assertGreaterEqual(end, start)
        return receipt

    def test_mounted_output_requires_an_intact_optional_marker(self):
        marker = self.root / "output/ready"
        marker.write_bytes(b"wrong")
        self.invoke(self.spec, fail=True)
        marker.write_bytes(b"ready")
        self.invoke(self.spec)
        self.assertEqual(marker.read_bytes(), b"ready")

    def test_full_and_pair_keep_context_order_and_exact_bytes(self):
        for ids, order in [([], "cab"), (["b", "c"], "cb")]:
            spec = dict(self.spec, ids=ids)
            raw = (json.dumps(dict.fromkeys(order, "é")) + "\n").encode()
            self.assertEqual(self.invoke(spec), dict(sha256=sha(raw), size=len(raw)))
            self.assertEqual(self.result.read_bytes(), raw)
            self.invoke(spec, fail=True)
            self.assertEqual(self.result.read_bytes(), raw)
            self.result.unlink()

    def test_verify_complete_results_and_reject_changes(self):
        outputs = {}
        for name in ("r0", "r1"):
            candidate = self.root / "code/candidate.py"
            if name == "r1":
                candidate.write_bytes(candidate.read_bytes().replace(b'doc["context"]["value"]', b'"other"'))
            spec = dict(self.spec, code=sha(candidate.read_bytes()))
            outputs[name] = self.invoke(spec)["sha256"]
            self.result.parent.rename(self.root.parent / name)
            self.result.parent.mkdir()
        self.result.parent.rmdir()
        (self.root / "code/candidate.py").unlink()
        (self.root / "code").rmdir()
        for name in outputs:
            (self.root.parent / name).rename(self.root / name)
        audit = self.root / "audit"
        audit.mkdir()
        labels = json.dumps(dict.fromkeys("cab", "é")).encode()
        grader = b"""
import json, sys
from pathlib import Path
assert set(p.name for p in Path.cwd().iterdir()) == {"cases.json","output.json","labels.json","grade.py"}
assert sys.argv[-1] == "exact"
labels, out = [json.loads(Path(p).read_bytes()) for p in sys.argv[2:4]]
assert labels.keys() == out.keys()
print(json.dumps(dict(rows=[dict(id=k, expected=labels[k], actual=v, ok=labels[k]==v, detail="ok")
                            for k,v in out.items()], metrics={"n":3})))
"""
        (audit / "grade.py").write_bytes(grader)
        (audit / "labels.json.gz").write_bytes(gzip.compress(labels))
        spec = dict(action="verify", rule="exact", input=self.spec["input"],
                    labels=sha(labels), grader=sha(grader), outputs=outputs)
        grades = {}
        for name, value in (("r0", "é"), ("r1", "other")):
            rows = [dict(id=k, expected="é", actual=value, ok=value == "é", detail="ok") for k in "cab"]
            grades[name] = sha(json.dumps(dict(metrics={"n": 3}, rows=rows), sort_keys=True,
                                          ensure_ascii=False, separators=(",", ":")).encode())
        self.assertEqual(self.invoke(spec), {"grades": grades})
        self.invoke(dict(spec, labels="0"*64), fail=True)
        self.invoke(dict(spec, grader="0"*64), fail=True)
        other = self.root / "r1/result.json"
        other.write_bytes(other.read_bytes() + b" ")
        self.invoke(spec, fail=True)
        for key in ("../r0", "r6", "output", "r00"):
            with self.assertRaises(ValueError):
                task.command(dict(spec, outputs={key: outputs["r0"]}))

    def test_size_and_output_collision(self):
        from unittest.mock import patch

        with patch.object(task.runner, "_DATA", 8), self.assertRaises(ValueError):
            task.perform(self.root, self.spec)
        with patch.object(task.runner, "_CODE", 8), self.assertRaises(ValueError):
            task.perform(self.root, self.spec)
        self.assertFalse(self.result.exists())

        def race(code, inputs):
            self.result.write_bytes(b"first writer")
            return b"second writer"

        with patch.object(task.runner, "execute", race), self.assertRaises(FileExistsError):
            task.perform(self.root, self.spec)
        self.assertEqual(self.result.read_bytes(), b"first writer")

    def test_reject_ambiguous_specs_and_changed_tools(self):
        for change in [dict(ids=["a"]), dict(ids=["a", "a"]), dict(code="A"*64),
                       dict(ids=["x", "y;exit"]), dict(action="run;exit"), dict(extra="x")]:
            with self.assertRaises(ValueError):
                task.command(dict(self.spec, **change))
        for script in (self.root / "tool").iterdir():
            original = script.read_bytes()
            script.write_bytes(b'print("unexpected")')
            self.invoke(self.spec, fail=True)
            script.write_bytes(original)
        self.assertFalse(self.result.exists())

    def test_reject_excess_mounts_links_and_mismatched_bytes(self):
        self.invoke(dict(self.spec, ids=["a", "missing"]), fail=True)
        self.invoke(dict(self.spec, code="0"*64), fail=True)
        (self.root / "audit").mkdir()
        self.invoke(self.spec, fail=True)
        (self.root / "audit").rmdir()
        self.cases.rename(self.root.parent / "outside")
        self.cases.symlink_to(self.root.parent / "outside")
        self.invoke(self.spec, fail=True)
        self.cases.unlink()
        self.cases.write_bytes(gzip.compress(b"{}"))
        self.invoke(self.spec, fail=True)
        self.assertFalse(self.result.exists())
