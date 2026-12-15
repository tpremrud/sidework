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
    return dict(id=id,actual=str(got),expected=str(want),detail=sys.argv[4],severity="critical" if not got else "other",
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
            env={
                "HOME": str(self.root),
                "PATH": os.defpath,
                "SIDEWORK_DATA_DIR": str(self.library),
            },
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

    def test_preview_includes_candidate_changes_without_running_either_file(self):
        preview = self.cli("preview", self.manifest)
        self.assertIsNone(preview["region"])
        (change,) = preview["changes"]
        self.assertEqual((change["id"], change["file"]), ("test", "test.py"))
        self.assertTrue(change["diff"].startswith("--- current.py\n+++ test.py"))
        self.assertIn("+import", self.cli_diff(b"import sys\n"))
        self.assertIn("identical", self.cli_diff((self.source / "current.py").read_bytes()))
        self.assertIn("Review", self.cli_diff(b"pass\n" * 20000))
        self.assertIn("Review", self.cli_diff(b"# \xff"))
        self.assertEqual(self.cli("list")["runs"], [])

    def cli_diff(self, content):
        self.testcode.write_bytes(content)
        return self.cli("preview", self.manifest)["changes"][0]["diff"]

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
        self.assertEqual(
            [(j["lost"], j["gained"], j["critical"]) for j in view["jobs"]], [(0, 0, 0), (1, 1, 1)]
        )
        self.assertEqual([r["outcome"] for r in view["rows"]], ["lost", "gained", "miss"])
        self.source.rename(self.root / "gone")
        self.assertEqual(len(self.cli("list")["runs"]), 1)
        self.assertEqual(view, self.cli("show", first["run"]))

    def pair(self, run, pin="blue", save=True):
        args = ["pair", run, "--candidate", "test", "--loss", "red", "--pin", pin, "--rule", "one"]
        preview = self.cli(*args)
        if save:
            return self.cli(*args, "--save", preview["digest"])
        return preview

    def test_regrade_is_linked_and_pair_discloses_only_reviewed_rows(self):
        view = self.start()
        run = view["run"]
        self.cli("regrade", run, "--rule", "any")
        other = self.cli("show", run, "--rule", "any")
        self.assertEqual([j["passed"] for j in other["jobs"]], [1, 2])
        self.assertEqual(
            [j["output_sha256"] for j in view["jobs"]], [j["output_sha256"] for j in other["jobs"]]
        )
        self.assertEqual(view["receipt"], self.cli("show", run)["receipt"])
        preview = self.pair(run, save=False)
        path = Path(preview["path"])
        self.assertFalse(path.exists())
        self.cli(
            "pair",
            run,
            "--candidate",
            "test",
            "--loss",
            "red",
            "--pin",
            "green",
            "--rule",
            "one",
            reject=True,
        )
        self.assertEqual(self.pair(run), preview)
        payload = path.read_bytes()
        self.assertNotIn(b"green", payload)
        self.assertEqual(json.loads(payload)["loss"]["actual"], "0")
        self.assertEqual(json.loads(payload)["pin"]["actual"], "1")
        doc = self.library / "comparisons" / "objects" / other["receipt"]
        original = doc.read_bytes()
        doc.write_bytes(original + b" ")
        self.cli("show", run, "--rule", "any", reject=True)
        self.assertEqual(view["receipt"], self.cli("show", run)["receipt"])
        doc.write_bytes(original)
        self.assertEqual(other, self.cli("show", run, "--rule", "any"))
        output = self.library / "comparisons" / "objects" / view["jobs"][1]["output_sha256"]
        output.write_bytes(b"changed")
        self.assertEqual(self.cli("list")["runs"][0]["evidence"], "unchecked")
        self.cli("show", run, reject=True)
        self.cli("regrade", run, "--rule", "any", reject=True)
        self.cli(
            "pair",
            run,
            "--candidate",
            "test",
            "--loss",
            "red",
            "--pin",
            "blue",
            "--rule",
            "one",
            reject=True,
        )

    def revise(self, run, pair):
        args = ["revise", run, self.testcode, "--pair", pair["digest"]]
        plan = self.cli(*args)
        self.assertEqual(plan["changed"], "test")
        self.assertIn("values", plan["diff"])
        return self.wait(self.cli(*args, "--digest", plan["digest"], "--key", uuid.uuid4().hex)["run"])

    def test_revision_runs_only_changed_code_with_pair_before_full(self):
        old = self.start()
        run = old["run"]
        pair = self.pair(run)
        args = ["revise", run, self.testcode, "--pair", pair["digest"]]
        self.cli(*args, reject=True)
        log = self.root / "runs"

        def variant(vals):
            self.testcode.write_text(
                "import pathlib,sys,json\nwith pathlib.Path("
                + repr(str(log))
                + ").open('a') as f: print(len(json.load(open(sys.argv[1]))['cases']),file=f)\n"
                + program(vals)
            )

        variant(dict(zip(self.ids, [1, 0, 1])))
        failed = self.revise(run, pair)
        self.assertEqual(failed["status"], "pair_failed")
        self.assertEqual(failed["pair_rule"], "one")
        self.assertEqual(log.read_text(), "2\n")
        self.assertFalse(failed["graded"])
        variant(dict.fromkeys(self.ids, 1))
        stale = self.cli(*args)
        variant(dict(zip(self.ids, [1, 1, 0])))
        self.cli(*args, "--digest", stale["digest"], "--key", uuid.uuid4().hex, reject=True)
        child = self.revise(run, pair)
        self.assertEqual(child["status"], "complete")
        self.assertEqual(child["parent"], run)
        self.assertEqual(
            (child["jobs"][1]["previous_lost"], child["jobs"][1]["previous_gained"]), (0, 1)
        )
        self.assertEqual(log.read_text(), "2\n2\n3\n")
        self.assertEqual(child["jobs"][0], old["jobs"][0])
        self.assertEqual([r["ok"] for r in child["rows"]], [True, True, False])
        self.assertEqual([r["previous"] for r in child["rows"]], ["0", "1", "2"])
        self.assertEqual(self.cli("show", run), old)
        self.cli("regrade", child["run"], "--rule", "any")
        after = self.cli("show", child["run"], "--rule", "any")
        self.assertEqual((after["rule"], after["pair_rule"]), ("any", "one"))
        self.assertEqual(child["pair_check"], after["pair_check"])
        self.assertEqual(log.read_text(), "2\n2\n3\n")
        self.assertEqual(
            self.cli("show", child["run"], "--rule", "any")["rows"][2]["previous_ok"], True
        )
        path = Path(pair["path"])
        path.write_bytes(path.read_bytes() + b" ")
        self.cli(*args, reject=True)

    def test_interrupted_candidate_can_resume_without_repeating_sibling(self):
        marker = self.root / "once"
        original = self.testcode.read_bytes()
        self.testcode.write_text(
            f"""from pathlib import Path
import os, signal
flag = Path({str(marker)!r})
if not flag.exists():
    flag.touch()
    os.kill(os.getpid(),signal.SIGKILL)
"""
            + original.decode()
        )
        baseline = self.source / "current.py"
        witness = self.root / "witness"
        baseline.write_text(
            f"with open({str(witness)!r},'a') as log: log.write('1')\n" + baseline.read_text()
        )
        stopped = self.start()
        run = stopped["run"]
        self.assertEqual(stopped["status"], "incomplete")
        self.assertEqual(stopped["jobs"][0]["state"], "saved")
        self.assertEqual(stopped["jobs"][1]["state"], "failed")
        self.assertEqual(stopped["rows"], [])
        self.source.rename(self.root / "moved")
        self.cli("retry", run, "--approve", "x", reject=True)
        self.cli("retry", run, "--approve", run)
        self.assertEqual(self.wait(run)["status"], "complete")
        self.cli("retry", run, "--approve", run, reject=True)
        self.assertEqual(witness.read_text(), "1")

    def test_completed_pair_survives_interrupted_full_check(self):
        run = self.start()["run"]
        pair = self.pair(run)
        witness = self.root / "counts"
        self.testcode.write_text(
            f"""from pathlib import Path
import json,sys
flag=Path({str(witness)!r})
amount=len(json.load(open(sys.argv[1]))['cases'])
with flag.open('a') as f:print(amount,file=f)
if amount==3 and len(flag.read_text().splitlines())==2:sys.exit(7)
"""
            + program(dict.fromkeys(self.ids, 1))
        )
        child = self.revise(run, pair)
        self.assertEqual(child["status"], "incomplete")
        self.cli("retry", child["run"], "--approve", child["run"])
        self.assertEqual(self.wait(child["run"])["status"], "complete")
        self.assertEqual(witness.read_text(), "2\n3\n3\n")

    def test_controller_interruption_with_a_live_candidate_blocks_early_retry(self):
        # This disposable controller exits without the normal Popen teardown.
        # The still-running script must keep the attempt lock until it exits.
        release = self.root / "release"
        started = self.root / "started"
        self.testcode.write_text(
            f"""from pathlib import Path
import time
started=Path({str(started)!r})
if not started.exists():
    started.touch()
    until=time.monotonic()+5
    while time.monotonic()<until and not Path({str(release)!r}).exists():time.sleep(.01)
"""
            + self.testcode.read_text()
        )
        result = self.drop_controller("running", started)
        try:
            self.assertTrue(started.exists())
            self.cli("retry", result, "--approve", result, reject=True)
        finally:
            release.touch()
        self.assertEqual(self.wait(result)["status"], "interrupted")
        self.cli("retry", result, "--approve", result)
        self.assertEqual(self.wait(result)["status"], "complete")

    def test_reconcile_file_published_before_ack(self):
        witness = self.root / "counts"
        for script in (self.source / "current.py", self.testcode):
            script.write_text(
                f"with open({str(witness)!r},'a') as f: print({script.name!r},file=f)\n"
                + script.read_text()
            )
        result = self.drop_controller("published", witness)
        self.assertEqual(self.wait(result)["status"], "interrupted")
        self.cli("retry", result, "--approve", result)
        self.assertEqual(self.wait(result)["status"], "complete")
        self.assertEqual(sorted(witness.read_text().splitlines()), ["current.py", "test.py"])

    def drop_controller(self, stage, marker):
        setup = """import os,sys,time,threading
sys.path.insert(0,sys.argv[1])
from pathlib import Path
import compare as c
p,files=c.describe(sys.argv[2])
c.launch=lambda *args:None
run=c.submit(p,files,c.sha(c.encode(p)),sys.argv[3])["run"]
print(run,flush=True)
if sys.argv[4]=="published":
    real=c.put
    def stopped(raw):
        d=real(raw)
        # Interrupt at the last candidate, after durable publication but before SQL acknowledgment.
        if len(list(Path(sys.argv[5]).read_text().splitlines()))==2 and stopped.count==1:os._exit(71)
        stopped.count+=1
        return d
    stopped.count=0
    c.put=stopped
else:
    def stop():
        for i in range(500):
            if Path(sys.argv[5]).exists():os._exit(71)
            time.sleep(.01)
    threading.Thread(target=stop,daemon=True).start()
with c.exclusive(run) as fd:c.worker(run,fd)
"""
        # A pipe held by a child would mask the live-candidate interval.
        with (self.root / "run").open("w") as out:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    "-c",
                    setup,
                    str(CLI.parent),
                    str(self.manifest),
                    self.key,
                    stage,
                    str(marker),
                ],
                env={
                    "HOME": str(self.root),
                    "PATH": os.defpath,
                    "SIDEWORK_DATA_DIR": str(self.library),
                },
                stdout=out,
                timeout=15,
            )
        self.assertEqual(proc.returncode, 71)
        return (self.root / "run").read_text().strip()
