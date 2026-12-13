"""No network. A private operator grant precedes any interaction with the service."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import comparison_archil as ca
from comparison_store import encode, sha


class Operator(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "scope"
        env = patch.dict(os.environ, {"SIDEWORK_COMPARISON_RELEASE": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        ca.init({"disk": "dsk-" + "0" * 16, "region": "aws-us-east-1", "name": "test"})
        self.ledger = ca.Ledger()
        self.plan = dict(
            parent=None,
            config={"candidates": [{"id": "a"}, {"id": "b"}], "rules": ["one", "any"]},
            rule="one",
        )
        self.plan["cloud"] = ca.preview(self.plan)
        self.token = sha(encode(self.plan))

    def test_copied_operator_state_cannot_replay_the_grant(self):
        import shutil

        self.ledger.arm("compare", self.token)
        copy = self.base / "copy"
        shutil.copytree(self.root, copy)
        with patch.dict(os.environ, {"SIDEWORK_COMPARISON_RELEASE": str(copy)}):
            with self.assertRaises(ValueError):
                ca.claim(ca.Ledger(), self.plan, "1" * 32)

    def test_preview_closed_until_armed(self):
        self.assertEqual(self.plan["cloud"]["calls"], 3)
        with patch.object(ca, "target") as target:
            with self.assertRaises(ValueError):
                with ca.session(self.plan, "1" * 32):
                    pass
            self.ledger.arm("compare", self.token)
            with self.assertRaises(ValueError):
                with ca.session(dict(self.plan, rule="any"), "2" * 32):
                    pass
            target.assert_not_called()

    def test_one_claim_per_phase_bound_to_the_original_run(self):
        self.ledger.arm("compare", self.token)
        ca.claim(self.ledger, self.plan, "1" * 32)
        with self.assertRaises(ValueError):
            ca.claim(self.ledger, self.plan, "2" * 32)
        with self.assertRaises(ValueError):
            self.ledger.arm("compare", self.token)
        self.ledger.arm("regrade", self.token, "any")
        with self.assertRaises(ValueError):
            ca.claim(self.ledger, self.plan, "2" * 32, "any")
        with self.assertRaises(ValueError):
            ca.claim(self.ledger, self.plan, "1" * 32, "one")
        ca.claim(self.ledger, self.plan, "1" * 32, "any")
        with self.assertRaises(ValueError):
            ca.claim(self.ledger, self.plan, "1" * 32, "any")

    def test_reservation_before_dispatch(self):
        self.ledger.arm("compare", self.token)
        ca.claim(self.ledger, self.plan, "1" * 32)
        self.ledger.intent("producer-0")
        self.ledger.record("producer-0", "unknown")
        with self.assertRaises(ValueError):
            self.ledger.intent("producer-0")
        with self.assertRaises(ValueError):
            self.ledger.intent("producer-5")
        with self.assertRaises(ValueError):
            self.ledger.export(3 << 30)
        with self.assertRaises(ValueError):
            self.ledger.idle()
        with patch.object(ca.time, "time", return_value=10**12):
            with self.assertRaises(ValueError):
                self.ledger.intent("producer-1")

    def test_readback_and_cleanup_refuse_replacements(self):
        disk = VirtualDisk(self.ledger)
        r = ca.Remote(
            self.ledger,
            disk,
            self.plan | {"config": dict(self.plan["config"], cases="x"), "hashes": {"x": "sha"}},
        )
        r.stage({"input/x": b"123", "input/y": b"abc"})
        disk.data["input/y"] = b"456"
        with self.assertRaises(ValueError):
            ca.cleanup(self.ledger, disk)
        self.assertEqual(len(disk.data), 2)
        disk.data["input/y"] = b"abc"
        disk.data["unrelated"] = b"other"
        with self.assertRaises(ValueError):
            ca.cleanup(self.ledger, disk)
        del disk.data["unrelated"]
        ca.cleanup(self.ledger, disk)
        self.assertEqual(disk.data, {})
        with self.assertRaises(ValueError):
            ca.preview(self.plan)

    def test_compare_regrade_and_repair_the_same_remote_inputs(self):
        import compare
        from test_compare import GRADE, program

        source = self.base / "suite"
        source.mkdir()
        cfg = dict(
            self.plan["config"],
            schema=1,
            name="Test",
            grader="grade.py",
            cases="cases.json",
            references="labels.json",
            candidates=[dict(id=k, file=k + ".py", name=k) for k in ("base", "one", "two")],
        )
        for name, body in {
            "comparison.json": json.dumps(cfg),
            "cases.json": json.dumps(dict(cases=[dict(id=k, title=k) for k in "abc"])),
            "labels.json": json.dumps(dict(a=1, b=1, c=1)),
            "grade.py": GRADE,
            "base.py": program(dict(a=1, b=0, c=1)),
            "one.py": program(dict(a=2, b=1, c=1)),
            "two.py": program(dict(a=1, b=1, c=0)),
        }.items():
            (source / name).write_text(body)
        data = self.base / "comparison"
        disk = VirtualDisk(self.ledger)

        @contextmanager
        def target(ledger):
            disk.ledger = ledger
            yield disk

        from argparse import Namespace
        from contextlib import closing
        from comparison_store import database, exclusive

        with (
            patch.dict(os.environ, {"SIDEWORK_DATA_DIR": str(data)}),
            patch.object(ca, "target", target),
            patch.object(compare, "launch"),
        ):
            plan, files = compare.describe(source / "comparison.json", True)
            digest = sha(encode(plan))
            with self.assertRaisesRegex(ValueError, "arm"):
                compare.submit(plan, files, digest, "0" * 32)
            self.assertEqual(compare.history()["runs"], [])
            self.ledger.arm("compare", digest)
            run = compare.submit(plan, files, digest, "1" * 32)["run"]
            self.assertEqual(compare.submit(plan, files, digest, "b" * 32), dict(run=run))
            self.assertEqual(len(compare.history()["runs"]), 1)
            with exclusive(run) as fd:
                compare.worker(run, fd)
            with closing(database()) as db:
                initial = compare.show(db, run)
            self.assertEqual(initial["jobs"][1]["passed"], 2)
            self.assertEqual(len(self.ledger.read()["jobs"]), 4)
            staged = disk.data.copy()
            self.ledger.arm("regrade", digest, "any")
            compare.regrade(run, "any", run)
            compare.regrade(run, "any", run)
            self.assertEqual(disk.data, staged)
            with closing(database()) as db:
                other = compare.show(db, run, "any")
            self.assertEqual(other["jobs"][1]["passed"], 3)
            self.assertEqual(len(other["cloud"]["jobs"]), 5)
            args = Namespace(run=run, rule="one", loss="a", pin="b", candidate="one", save=None)
            args.save = compare.handoff(args)["digest"]
            compare.handoff(args)
            script = source / "fix.py"
            script.write_text(program(dict(a=1, b=1, c=1)))
            args = Namespace(run=run, pair=args.save, file=script, digest=None, key=None)
            args.digest = compare.revise(args)["digest"]
            self.ledger.arm("revise", args.digest)
            args.key = "2" * 32
            child = compare.revise(args)["run"]
            with exclusive(child) as fd:
                compare.worker(child, fd)
            with closing(database()) as db:
                result = compare.show(db, child)
            self.assertEqual(len(result["cloud"]["jobs"]), 8)
            self.assertEqual(result["jobs"][1]["passed"], 3)
            self.assertEqual(result["parent"], run)
            self.assertEqual(result["pair_check"]["rows"][0]["id"], "a")
            self.assertEqual(
                set(disk.data) - set(staged),
                {
                    "pair/ready",
                    "revised/ready",
                    "revision/candidate.py",
                    "pair/result.json",
                    "revised/result.json",
                },
            )
            self.assertTrue(staged.items() <= disk.data.items())
            with closing(database()) as db:
                again = compare.show(db, run)
            self.assertEqual(again["receipt"], initial["receipt"])
            self.assertEqual(len(self.ledger.read()["boots"]), 8)
            ca.cleanup(self.ledger, disk)
            self.assertFalse(disk.data)
            with closing(database()) as db:
                self.assertEqual(compare.show(db, child), result)


class VirtualDisk:
    """Mount exactly the requested data. Synthetic IDs distinguish simulated calls only."""

    def __init__(self, ledger):
        self.data = {}
        self.ledger = ledger

    def inventory(self):
        return {k: len(v) for k, v in self.data.copy().items()}

    def put(self, k, v):
        if k in self.data:
            raise AssertionError(k)
        self.data[k] = v

    def get(self, k, size):
        return self.data[k]

    def delete(self, k):
        del self.data[k]

    def dispatch(self, operation, spec, paths):
        import comparison_task

        self.ledger.intent(operation)
        self.ledger.record(operation, "running")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for mount, folder in paths.items():
                (root / mount).mkdir()
                for path, data in self.data.copy().items():
                    if path.startswith(folder + "/"):
                        (root / mount / Path(path).name).write_bytes(data)
            result = comparison_task.perform(root, spec)
            result["boot"] = sha(operation.encode())
            if "output" in paths:
                self.put(paths["output"] + "/result.json", (root / "output/result.json").read_bytes())
            raw = encode(result).decode()
            self.ledger.record(operation, "completed", output=raw, exit=0)
            return raw
