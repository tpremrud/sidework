"""Black box comparisons in a disposable local project. No third-party packages."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

CLI = Path(__file__).with_name("compare.py")
GRADE = """
import json, sys
cases, labels, results = [json.load(open(p)) for p in sys.argv[1:4]]
def row(c):
    id = c["id"]
    got = results[id]
    want = labels[id]
    return dict(id=id,actual=str(got),expected=str(want),detail=sys.argv[4],
                ok=got == want or (got == 2 and sys.argv[4] == 'any'))
rows = list(map(row, cases['cases']))
print(json.dumps(dict(rows=rows, metrics=dict(misses=sum(not r['ok'] for r in rows)))))
"""


def program(answers):
    return (
        "import json,sys\nvalues=" + repr(answers) + "\n"
        "print(json.dumps({c['id']: values[c['id']] for c in json.load(open(sys.argv[1]))['cases']}))\n"
    )


class Comparison(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.root = Path(base.name).resolve()
        self.source = self.root / "my project"
        self.source.mkdir()
        self.library = self.root / "data"
        self.manifest = self.source / "comparison.json"
        self.config = dict(
            schema=1,
            name="Demo",
            cases="cases.json",
            references="labels.json",
            grader="grade.py",
            rules=["one", "any"],
            candidates=[dict(id=k, file=k + ".py", name=k) for k in ("current", "test")],
        )
        self.manifest.write_text(json.dumps(self.config))
        self.ids = ["red", "blue", "green"]
        (self.source / "cases.json").write_text(
            json.dumps(dict(cases=[dict(id=i, title="Color " + i) for i in self.ids], context={}))
        )
        (self.source / "labels.json").write_text(json.dumps(dict.fromkeys(self.ids, 1)))
        (self.source / "grade.py").write_text(GRADE)
        (self.source / "current.py").write_text(program(dict(zip(self.ids, [1, 0, 0]))))
        self.testcode = self.source / "test.py"
        self.testcode.write_text(program(dict(zip(self.ids, [0, 1, 2]))))
        self.key = uuid.uuid4().hex

    def cli(self, *args, reject=False):
        answer = subprocess.run(
            [sys.executable, "-IB", CLI, *args],
            capture_output=True,
            text=True,
            env={"HOME": str(self.root), "PATH": os.defpath, "SIDEWORK_DATA_DIR": str(self.library)},
            timeout=15,
        )
        self.assertEqual(answer.returncode, int(reject), answer.stderr + answer.stdout[:300])
        return json.loads(answer.stdout)

    def start(self):
        preview = self.cli("preview", self.manifest)
        run = self.cli("run", self.manifest, "--digest", preview["digest"], "--key", self.key)["run"]
        return self.wait(run)

    def wait(self, run):
        for _ in range(100):
            view = self.cli("show", run)
            if view["status"] != "running":
                return view
            time.sleep(0.05)
        self.fail("Controller did not settle")

    def test_preview_confirms_pinned_bytes_and_reopens_from_disk(self):
        preview = self.cli("preview", self.manifest)
        self.assertEqual(preview["count"], 3)
        self.assertEqual(preview["calls"], 0)
        self.assertEqual(self.cli("list")["runs"], [])
        args = ["run", self.manifest, "--digest", preview["digest"], "--key", self.key]
        original = self.testcode.read_bytes()
        self.testcode.write_bytes(original + b"\n")
        self.cli(*args, reject=True)
        self.assertFalse(self.cli("list")["runs"])
        self.testcode.write_bytes(original)
        with ThreadPoolExecutor(2) as pool:
            first, other = pool.map(lambda _: self.cli(*args), range(2))
        self.assertEqual(first, other)
        view = self.wait(first["run"])
        self.assertEqual(view["status"], "complete", view)
        self.assertEqual([r["outcome"] for r in view["rows"]], ["lost", "gained", "miss"])
        self.source.rename(self.root / "gone")
        self.assertEqual(len(self.cli("list")["runs"]), 1)
        self.assertEqual(view, self.cli("show", first["run"]))
