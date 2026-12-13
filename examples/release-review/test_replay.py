"""Exercise the actual importer, closed reply files and both saved grade views."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[1] / "runtime" / "search_checks.py"


class Replay(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Path(folder.name).resolve() / "Demo space"

    def invoke(self, script, *args, env=True):
        return subprocess.run([sys.executable, "-IB", script, *args],
                              env={"SIDEWORK_DATA_DIR": str(self.library)} if env else {},
                              cwd=self.library.parent, capture_output=True, text=True, timeout=12)

    def cli(self, *args):
        result = self.invoke(CLI, *args)
        self.assertEqual(result.returncode, 0, result.stdout[:150])
        return json.loads(result.stdout)

    def test_replay_and_inspect_without_mutation(self):
        run = self.invoke(HERE / "replay.py")
        self.assertEqual(run.returncode, 0, run.stderr[:160])
        self.assertIn("49/100", run.stdout)
        self.assertIn("51/100", run.stdout)
        record, = (self.library / "search-checks").iterdir()
        def fingerprints():
            return {p.name:sha256(p.read_bytes()).digest() for p in record.iterdir()}
        pins = fingerprints()
        data = self.cli("show", record.name)
        self.assertEqual((data["before_matches"], data["after_matches"]), (50, 50))
        self.assertEqual(set(data["counts"].values()), {25})
        one, two = [r["candidate_id"] for r in data["candidates"]]
        self.assertNotEqual(one, two)
        def verify(key, rule, matched, counts):
            result = self.cli("show", record.name, "--candidate", key, "--rule", rule)["candidate"]
            self.assertEqual(result["candidate_id"], key)
            self.assertEqual(result["coverage"], "complete")
            self.assertEqual(result["matched"], matched)
            self.assertEqual([result["counts"][k] for k in ("fixed_loss","lost_win","new_regression")], counts)
            return {r["id"]:r["outcome"] for r in result["rows"]}
        verify(one, "target", 50, [25,25,0])
        targets = verify(two, "target", 49, [6,6,1])
        approved = verify(two, "accepted", 51, [7,5,1])
        for scores in (targets,approved):
            self.assertEqual(scores["Q001"], "fixed_loss")
            self.assertEqual(scores["Q002"], "still_right")
            self.assertEqual(scores["Q006"], "lost_win")
            self.assertEqual(scores["Q035"], "new_regression")
        self.assertEqual({q for q in targets if targets[q]!=approved[q]}, {"Q037","Q042"})
        self.assertEqual(self.invoke(HERE/"replay.py").returncode, 0)
        self.assertEqual(fingerprints(), pins)
        body = record / "candidate-2.json"
        body.write_bytes(body.read_bytes().replace(b"hook-kit", b"hook-mat"))
        damaged = fingerprints()
        result = self.invoke(HERE/"replay.py")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("51/100", result.stdout)
        self.assertEqual(fingerprints(), damaged)
        other = record / "candidate-1.json"
        other.unlink()
        result = self.invoke(HERE/"replay.py", "--restore-missing")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("51/100", result.stdout)
        self.assertFalse(other.exists())
        self.assertEqual(fingerprints()[body.name], damaged[body.name])

    def test_restore_only_missing_recorded_replies(self):
        script = HERE / "replay.py"
        self.assertEqual(self.invoke(script).returncode, 0)
        record, = (self.library / "search-checks").iterdir()
        original = {p.name:p.read_bytes() for p in record.iterdir()}
        for versions in ((1,), (2,), (1, 2)):
            with self.subTest(versions=versions):
                for version in versions:
                    (record / f"candidate-{version}.json").unlink()
                blocked = self.invoke(script)
                self.assertNotEqual(blocked.returncode, 0)
                self.assertIn("--restore-missing", blocked.stderr)
                self.assertNotIn("51/100", blocked.stdout)
                abbreviated = self.invoke(script, "--r")
                self.assertEqual(abbreviated.returncode, 2)
                for version in versions:
                    self.assertFalse((record / f"candidate-{version}.json").exists())
                recovered = self.invoke(script, "--restore-missing")
                self.assertEqual(recovered.returncode, 0, recovered.stderr)
                self.assertIn("51/100", recovered.stdout)
                self.assertEqual({p.name:p.read_bytes() for p in record.iterdir()}, original)

    def test_restoration_refuses_an_unpinned_or_different_library(self):
        script = HERE / "replay.py"
        self.assertNotEqual(self.invoke(script, "--restore-missing").returncode, 0)
        self.assertFalse(self.library.exists())
        self.assertEqual(self.invoke(script).returncode, 0)
        record, = (self.library / "search-checks").iterdir()
        (record / "candidate-1.json").unlink()
        pin = record / "candidate-1.pin"
        pin.unlink()
        for value in (None, b"0" * 64 + b"\n"):
            if value:
                pin.write_bytes(value)
            before = {p.name:p.read_bytes() for p in record.iterdir()}
            self.assertNotEqual(self.invoke(script, "--restore-missing").returncode, 0)
            self.assertEqual({p.name:p.read_bytes() for p in record.iterdir()}, before)

    def test_restore_never_replaces_symlinks_or_uses_a_changed_snapshot(self):
        script = HERE / "replay.py"
        self.assertEqual(self.invoke(script).returncode, 0)
        record, = (self.library / "search-checks").iterdir()
        original = record / "candidate-2.json"
        away = self.library / "other.json"
        original.rename(away)
        original.symlink_to(away)
        result = self.invoke(script, "--restore-missing")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(original.is_symlink())
        original.unlink()
        snapshot = record / "snapshot.json"
        snapshot.write_bytes(snapshot.read_bytes().replace(b"Pink lights", b"Pink nights"))
        result = self.invoke(script, "--restore-missing")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(original.exists())
        self.assertNotIn("51/100", result.stdout)

    def test_no_implicit_library(self):
        run = self.invoke(HERE/"replay.py", env=False)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("SIDEWORK_DATA_DIR", run.stderr)
        self.assertFalse(self.library.exists())

    def test_bad_fixture_stops_before_import(self):
        # Replace a recording in memory so the real example directory stays untouched.
        import runpy
        from unittest.mock import patch
        program = runpy.run_path(str(HERE/"replay.py"))
        old = Path.read_bytes
        def read(path):
            return old(path) + (b"!" if path.name == "brand.json" else b"")
        with patch.object(Path, "read_bytes", read), patch.dict(
                os.environ, {"SIDEWORK_DATA_DIR":str(self.library)}, clear=True):
            with self.assertRaises(SystemExit):
                program["main"]()
        self.assertFalse(self.library.exists())

    def test_check_uses_only_previously_verified_bytes(self):
        import runpy
        from unittest.mock import patch
        main = runpy.run_path(str(HERE / "replay.py"))["main"]
        original = main.__globals__["request"]
        seen = []
        def witness(library, command, *args):
            if command in {"check", "import"}:
                path = Path(args[1] if command == "check" else args[0])
                self.assertNotEqual(path.parent, HERE)
                self.assertEqual(path.read_bytes(), (HERE / path.name).read_bytes())
                seen.append(path)
            return original(library, command, *args)
        with patch.dict(main.__globals__, {"request":witness}), patch.dict(
                os.environ, {"SIDEWORK_DATA_DIR":str(self.library)}, clear=True):
            main()
        self.assertEqual(len(seen), 3)
        self.assertFalse(any(path.exists() for path in seen))


if __name__ == "__main__":
    unittest.main()
