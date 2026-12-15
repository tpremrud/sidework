"""Exercise the public repair commands with an isolated executable in place of Codex."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

HERE = Path(__file__).resolve().parent
CLI = HERE / "comparison_repair.py"

# This process receives the same stdin and output schema as the real CLI.
STUB = r"""
import json, sys, pathlib, time
here = pathlib.Path(__file__).parent
args = sys.argv[1:]
if '--version' in args:
    print('codex-cli 0.175.0')
    sys.exit()
if 'login' in args:
    print('Logged in using ChatGPT', file=sys.stderr)
    sys.exit()
assert 'exec' in args and '--output-schema' in args and '--ephemeral' in args
data = sys.stdin.buffer.read()
with (here/'sent').open('ab') as out:
    out.write(json.dumps(data.decode()).encode()+b'\n')
request = json.loads(data)
while (here/'wait').exists():
    time.sleep(0.025)
message = json.dumps(dict(request=request['request'], summary='Consider explicit exclusions.',
                          source=(here/'answer').read_text()))
out = pathlib.Path(args[args.index('-o' if '-o' in args else '--output-last-message')+1])
out.write_text(message)
for event in [dict(type='thread.started',thread_id='mock'),dict(type='turn.started'),
              dict(type='item.completed',item=dict(id='item_1',type='agent_message',text=message)),
              dict(type='turn.completed',usage=dict(input_tokens=10,output_tokens=10,cached_input_tokens=0))]:
    print(json.dumps(event))
"""


class Repair(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.root = Path(base.name).resolve()
        (self.root / ".codex").mkdir()
        self.source = self.root / "my project"
        shutil.copytree(HERE.parent / "examples/compare/search", self.source)
        self.manifest = self.source / "comparison.json"
        self.library = self.root / "library"
        self.env = {
            "HOME": str(self.root),
            "PATH": str(self.root) + ":" + os.defpath,
            "SIDEWORK_DATA_DIR": str(self.library),
        }
        self.stub = self.root / "codex"
        self.stub.write_text("#!" + sys.executable + " -I\n" + STUB)
        self.stub.chmod(0o700)
        self.sent = self.root / "sent"
        self.answer = self.root / "answer"
        self.answer.write_bytes((self.source / "repaired.py").read_bytes())
        self.run_fixture()

    def run_fixture(self):
        plan = self.cli("preview", self.manifest, cli="compare.py")
        self.run_id = self.cli(
            "run",
            self.manifest,
            "--digest",
            plan["digest"],
            "--key",
            uuid.uuid4().hex,
            cli="compare.py",
        )["run"]
        self.assertEqual(self.finished(self.run_id)["jobs"][1]["passed"], 6)
        self.keys = [
            self.run_id,
            "--rule=exact",
            "--candidate=a",
            "--loss=q006",
            "--pin=q002",
        ]

    def cli(self, *args, cli=CLI, reject=False):
        proc = subprocess.run(
            [sys.executable, "-IB", HERE / cli, *args],
            env=self.env,
            timeout=15,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, int(reject), proc.stderr + proc.stdout[:160])
        return json.loads(proc.stdout)

    def finished(self, run):
        until = time.monotonic() + 10
        while time.monotonic() < until:
            value = self.cli("show", run, cli="compare.py")
            if value["status"] != "running":
                return value
            time.sleep(0.03)
        self.fail("Did not finish")

    def ask(self, preview):
        return self.cli("ask", *self.keys, "--approve", preview["offer"]["digest"])

    def wait(self, preview, phase="ready"):
        until = time.monotonic() + 10
        while time.monotonic() < until:
            state = self.cli("status", preview["digest"])
            if state["phase"] != "working":
                self.assertEqual(phase, state["phase"], state)
                return state
            time.sleep(0.03)
        self.fail("Codex did not return")

    def test_invisible_bom_in_product_title_is_reviewable_and_lossless(self):
        path = self.source / "cases.json"
        data = json.loads(path.read_text())
        case = next(row for row in data["cases"] if row["id"] == "q006")
        case["products"][0]["title"] += "\ufeff"
        path.write_text(json.dumps(data))
        self.run_fixture()
        preview = self.cli("preview", *self.keys)
        self.assertIn("offer", preview, preview.get("unavailable"))
        prompt = preview["offer"]["prompt"]
        self.assertIn(r"\ufeff", prompt)
        self.assertNotIn("\ufeff", prompt)
        self.assertIn(case, json.loads(prompt)["examples"])
        self.ask(preview)
        self.wait(preview)
        self.assertEqual(json.loads(self.sent.read_text()), prompt)

    def test_request_then_review_then_one_rerun(self):
        old = (self.source / "a.py").read_bytes()
        preview = self.cli("preview", *self.keys)
        self.assertFalse(self.sent.exists() or Path(preview["path"]).exists())
        self.assertEqual(preview["offer"]["model"], "gpt-5.6-luna")
        self.ask(preview)
        self.wait(preview)
        (prompt,) = self.sent.read_text().splitlines()
        self.assertEqual(json.loads(prompt), preview["offer"]["prompt"])
        task = json.loads(json.loads(prompt))
        self.assertEqual(task["source"], old.decode())
        self.assertEqual({r["id"] for r in task["examples"]}, {"q006", "q002"})
        for private in (
            "orange backpack",
            "q005",
            str(self.root),
            "labels.json",
            '"context"',
        ):
            self.assertNotIn(private, prompt)
        self.assertEqual(len(self.cli("list", cli="compare.py")["runs"]), 1)
        review = self.cli("review", preview["digest"])
        self.assertIn("+def intent(", review["diff"])
        options = ("run", preview["digest"], "--approve", review["digest"])
        child = self.cli(*options)["run"]
        result = self.finished(child)
        self.assertEqual(result["jobs"][1]["passed"], 7)
        self.assertEqual(result["parent"], self.run_id)
        self.assertTrue(all(r["ok"] for r in result["pair_check"]["rows"]))
        self.assertEqual(self.cli(*options)["run"], child)
        self.assertEqual(len(self.cli("list", cli="compare.py")["runs"]), 2)
        self.assertEqual((self.source / "a.py").read_bytes(), old)
        self.assertEqual(len(self.sent.read_text().splitlines()), 1)

    def test_concurrent_requests_share_one_attempt_and_survive_restart(self):
        preview = self.cli("preview", *self.keys)
        hold = self.root / "wait"
        hold.touch()
        try:
            with ThreadPoolExecutor(2) as pool:
                a, b = list(pool.map(self.ask, [preview, preview]))
            self.assertEqual(a, b)
            self.assertEqual(
                self.cli("preview", *self.keys)["task"]["phase"], "working"
            )
            current = self.cli("show", self.run_id, cli="comparison_review.py")
            self.assertEqual(current["repairs"][0]["phase"], "working")
        finally:
            hold.unlink()
        self.wait(preview)
        self.assertEqual(
            self.cli("list", cli="comparison_review.py")["runs"][0]["repairs"],
            ["ready"],
        )
        self.ask(preview)
        self.assertEqual(len(self.sent.read_text().splitlines()), 1)
        self.assertFalse(self.cli("preview", *self.keys).get("offer"))

    def test_changed_source_before_send_or_review(self):
        preview = self.cli("preview", *self.keys)
        for name in ("a.py", "grade.py", "cases.json"):
            path = self.source / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            self.cli(
                "ask", *self.keys, "--approve", preview["offer"]["digest"], reject=True
            )
            self.assertFalse(self.sent.exists())
            path.write_bytes(original)
        self.ask(preview)
        job = self.wait(preview)
        key = preview["digest"]
        review = self.cli("review", key)
        for path in (
            self.source / "a.py",
            self.source / "grade.py",
            Path(job["path"]),
            Path(preview["path"]),
        ):
            raw = path.read_bytes()
            path.write_bytes(raw.replace(b"a", b"b", 1))
            self.cli("run", key, "--approve", review["digest"], reject=True)
            self.assertEqual(len(self.cli("list", cli="compare.py")["runs"]), 1)
            path.write_bytes(raw)
        self.assertEqual(review, self.cli("review", key))
        self.cli("run", key, "--approve", "a" * 64, reject=True)
        self.assertEqual(len(self.sent.read_text().splitlines()), 1)

    def test_different_pin_or_executable_requires_new_review(self):
        p = self.cli("preview", *self.keys)
        self.cli(
            "ask",
            *self.keys[:-1],
            "--pin=q001",
            "--approve",
            p["offer"]["digest"],
            reject=True,
        )
        self.stub.write_text(self.stub.read_text() + "\n# Updated CLI")
        self.cli("ask", *self.keys, "--approve", p["offer"]["digest"], reject=True)
        self.assertFalse(self.sent.exists())

    def test_preserve_manual_route_without_auth(self):
        self.stub.unlink()
        p = self.cli("preview", *self.keys)
        self.assertIn("unavailable", p)
        self.assertNotIn("offer", p)
        self.cli("pair", *self.keys, "--save", p["digest"], cli="compare.py")
        self.assertTrue(Path(p["path"]).is_file())

    def test_missing_login_no_resend(self):
        self.stub.write_text(
            self.stub.read_text().replace("Logged in using ChatGPT", "Other credential")
        )
        p = self.cli("preview", *self.keys)
        self.ask(p)
        state = self.wait(p, "failed")
        self.assertEqual(state["failure"], "login")
        self.assertNotIn("Other credential", json.dumps(state))
        self.ask(p)
        self.assertFalse(self.sent.exists())
        self.assertFalse(self.cli("preview", *self.keys).get("offer"))

    def test_failure_stage_is_safe_and_does_not_retry(self):
        for category, pin, edit in (
            ("command", "q001", "raise SystemExit('private text')"),
            ("events", "q002", "print('private text')"),
            ("output", "q007", "out.write_text('private text')"),
        ):
            keys = [*self.keys[:-1], "--pin=" + pin]
            self.stub.write_text("#!" + sys.executable + " -I\n" + STUB + edit + "\n")
            p = self.cli("preview", *keys)
            self.ask_for(p, keys)
            state = self.wait(p, "failed")
            self.assertEqual(state, {"phase":"failed", "pair":p["digest"], "failure":category})
            self.ask_for(p, keys)
            self.assertEqual(self.cli("status", p["digest"]), state)
        self.assertEqual(len(self.sent.read_text().splitlines()), 3)
        self.assertEqual(len(self.cli("list", cli="compare.py")["runs"]), 1)

    def test_declines_and_wrong_request_never_run(self):
        p = self.cli("preview", *self.keys)
        self.answer.write_text("")
        self.ask(p)
        self.wait(p, "declined")
        self.cli("review", p["digest"], reject=True)
        self.answer.write_bytes((self.source / "repaired.py").read_bytes())
        self.stub.write_text(
            self.stub.read_text().replace(
                "request=request['request']", "request='wrong'"
            )
        )
        p = self.cli("preview", *self.keys[:-1], "--pin=q001")
        self.ask_for(p, [*self.keys[:-1], "--pin=q001"])
        self.assertEqual(self.wait(p, "failed")["failure"], "proposal")
        self.assertEqual(len(self.cli("list", cli="compare.py")["runs"]), 1)

    def ask_for(self, p, keys):
        return self.cli("ask", *keys, "--approve", p["offer"]["digest"])

    def test_no_execution_on_return_and_pair_failure_stops_full(self):
        marker = self.root / "executed"
        self.answer.write_text(
            "from pathlib import Path\nPath("
            + repr(str(marker))
            + ").write_text('once')\n"
            + (self.source / "a.py").read_text()
        )
        p = self.cli("preview", *self.keys)
        self.ask(p)
        self.wait(p)
        review = self.cli("review", p["digest"])
        self.assertFalse(marker.exists())
        revision = self.cli("run", p["digest"], "--approve", review["digest"])
        child = self.finished(revision["run"])
        self.assertEqual(child["status"], "pair_failed")
        self.assertIsNone(child["jobs"][1]["output_sha256"])
        self.assertTrue(marker.exists())

    def test_large_patch_cannot_skip_review(self):
        self.answer.write_text(
            "# test\n" * 350 + (self.source / "repaired.py").read_text()
        )
        p = self.cli("preview", *self.keys)
        self.ask(p)
        self.wait(p)
        self.cli("review", p["digest"], reject=True)
        self.assertEqual(len(self.cli("list", cli="compare.py")["runs"]), 1)

    def test_preview_is_bound_to_the_login_profile(self):
        preview = self.cli("preview", *self.keys)
        other = self.root / "another profile"
        other.mkdir()
        self.env["CODEX_HOME"] = str(other)
        self.cli(
            "ask", *self.keys, "--approve", preview["offer"]["digest"], reject=True
        )
        self.assertFalse(self.sent.exists())

    def test_worker_termination_reaps_own_cli_and_never_resends(self):
        import signal

        self.stub.write_text(
            self.stub.read_text()
            .replace(
                "data = sys.stdin.buffer.read()",
                "import os\n(here/'pid').write_text(str(os.getppid()))\ndata = sys.stdin.buffer.read()",
            )
            .replace(
                "message = json.dumps",
                "(here/'continued').touch()\nmessage = json.dumps",
            )
        )
        hold = self.root / "wait"
        hold.touch()
        try:
            p = self.cli("preview", *self.keys)
            self.ask(p)
            for _ in range(100):
                if self.sent.exists():
                    break
                time.sleep(0.03)
            self.assertTrue(self.sent.exists())
            os.kill(int((self.root / "pid").read_text()), signal.SIGTERM)
            self.wait(p, "unknown")
        finally:
            hold.unlink()
            time.sleep(0.12)
        self.assertFalse((self.root / "continued").exists())
        self.ask(p)
        self.assertEqual(len(self.sent.read_text().splitlines()), 1)
