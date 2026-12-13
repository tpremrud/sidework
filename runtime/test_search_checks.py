"""Exercise personal golden sets through the standalone CLI and fresh processes."""

import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import unittest


CLI = Path(__file__).with_name("search_checks.py")
GOLDEN = [
    {"id": "lamp", "query": "blue desk lamp", "expected": "lamp-blue", "before": "lamp-blue", "after": "lamp-red"},
    {"id": "kettle", "query": "steel kettle", "expected": "kettle-steel", "before": "kettle-glass", "after": "kettle-steel"},
    {"id": "chair", "query": "oak chair", "expected": "chair-oak", "before": "chair-oak", "after": "chair-oak"},
    {"id": "mug", "query": "white mug", "expected": "mug-white", "before": "mug-red", "after": "mug-glass"},
]


class PersonalSearchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "golden.jsonl"
        self.source.write_text("".join(json.dumps(row) + "\n" for row in GOLDEN), encoding="utf-8")
        self.env = {"PATH": os.environ["PATH"], "SIDEWORK_DATA_DIR": str(self.root / "data")}

    def wire(self, *argv, status=0):
        result = subprocess.run([sys.executable, "-IB", str(CLI), *map(str, argv)],
                                env=self.env, capture_output=True, check=False, timeout=5)
        self.assertEqual(result.returncode, status, result.stderr or result.stdout)
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def call(self, *argv, status=0):
        return json.loads(self.wire(*argv, status=status))

    def invalid(self, *argv):
        value = self.call(*argv, status=1)
        self.assertEqual(set(value), {"schema", "status", "error"})
        self.assertEqual(value["status"], "invalid")
        self.assertNotIn(str(self.root), value["error"])

    def import_run(self):
        return self.call("import", self.source, "--name", "Catalog sample")

    def test_import_counts_and_reopens_without_original_source(self):
        run = self.import_run()
        self.assertEqual(run["run_id"], "9d149f1d14e8beca33cc821c5ad2cb023c04ccc74dcdb4c603ab0de905efdfaf")
        self.assertNotIn("rule", run)
        self.assertEqual(run["counts"], {"lost": 1, "gained": 1, "stayed_right": 1, "both_wrong": 1})
        self.assertEqual((run["before_matches"], run["after_matches"], run["selected_id"]), (2, 2, "lamp"))
        self.assertEqual(run, self.import_run())
        self.source.unlink()
        reopened = self.call("show", run["run_id"])
        self.assertEqual(reopened, run)
        self.assertEqual(self.call("list")["runs"], [
            {"run_id": run["run_id"], "name": "Catalog sample", "total": 4},
        ])

    def test_export_is_label_free_stable_and_specific_to_the_run(self):
        run = self.import_run()
        task = self.call("export", run["run_id"])
        self.assertEqual(set(task), {"schema", "assignment_sha256", "rows"})
        self.assertEqual(task["schema"], "sidework.search-checks.assignment.v1")
        self.assertEqual(task["rows"], [{"id": row["id"], "query": row["query"]} for row in GOLDEN])
        self.assertEqual(task, self.call("export", run["run_id"]))
        renamed = self.call("import", self.source, "--name", "Another release")
        self.assertNotEqual(task["assignment_sha256"], self.call("export", renamed["run_id"])["assignment_sha256"])

    def reply(self, run_id, choices):
        task = self.call("export", run_id)
        path = self.root / "reply.json"
        payload = {"schema": "sidework.search-checks.reply.v1", "assignment_sha256": task["assignment_sha256"],
                   "results": [{"id": key, "actual": value} for key, value in choices.items()]}
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_check_keeps_misses_and_missing_separate_on_restart(self):
        run_id = self.import_run()["run_id"]
        reply = self.reply(run_id, {"lamp": "lamp-blue", "kettle": "kettle-glass", "chair": "chair-pine"})
        grade = self.call("check", run_id, reply)
        self.assertEqual((grade["coverage"], grade["matched"], grade["total"]), ("incomplete", 1, 4))
        self.assertEqual([row["outcome"] for row in grade["rows"]],
                         ["fixed_loss", "lost_win", "new_regression", "missing"])
        self.assertEqual(grade["rows"][-1]["expected"], "mug-white")
        self.assertIsNone(grade["rows"][-1]["actual"])
        self.assertEqual(self.call("check", run_id, reply), grade)
        reply.unlink()
        summary = self.call("show", run_id)
        self.assertIsNone(summary["candidate"])
        self.assertEqual(summary["candidates"], [{"version": 1, "candidate_id": grade["candidate_id"]}])
        self.assertEqual(summary["latest_candidate_id"], grade["candidate_id"])
        self.assertEqual(self.call("show", run_id, "--candidate", grade["candidate_id"])["candidate"], grade)

    def test_invalid_import_creates_no_run(self):
        valid = self.source.read_bytes()
        cases = [valid + valid, valid.replace(b'"id":', b'"id":"other","id":', 1),
                 valid + valid.split(b'\n', 1)[0].replace(b'"lamp"', b'"LAMP"', 1) + b'\n',
                 valid + b'{', valid.replace(b'lamp-blue', b'\xff', 1),
                 valid.replace(b'desk lamp', b'desk\\u001b lamp', 1),
                 valid.replace(b'desk lamp', b'local\\\\path', 1),
                 valid.replace(b'\n', b'\v'),
                 valid.replace(b'desk lamp', b'example.dev', 1),
                 valid.replace(b'desk lamp', b'dev@example.test', 1),
                 valid.replace(b'lamp-blue', b'glpat-this-is-a-test-fixture', 1),
                 b''.join(json.dumps({**GOLDEN[0], "id": str(i)}).encode() + b'\n' for i in range(101))]
        for index, data in enumerate(cases):
            with self.subTest(index=index):
                self.source.write_bytes(data)
                self.invalid("import", self.source, "--name", "Catalog sample")
                self.assertEqual(self.call("list")["runs"], [])
        self.source.write_bytes(valid.replace(b'blue desk lamp', 'ランプ azul 1.5'.encode(), 1))
        self.assertEqual(self.import_run()["rows"][0]["query"], "ランプ azul 1.5")

    def test_rejects_bad_reply_and_uses_explicit_candidate_versions(self):
        run_id = self.import_run()["run_id"]
        other_id = self.call("import", self.source, "--name", "Another release")["run_id"]
        reply = self.reply(run_id, {"lamp": "lamp-blue", "mug": "mug-white"})
        clean = reply.read_bytes()
        self.invalid("check", other_id, reply)
        self.invalid("check", run_id, reply, "--version", 2)
        for bad in (clean.replace(b'"mug"', b'"lamp"'), clean.replace(b'"mug"', b'"extra"'),
                    clean.replace(b'"actual":', b'"actual":"mug-red","actual":', 1)):
            reply.write_bytes(bad)
            self.invalid("check", run_id, reply)
            self.assertEqual(self.call("show", run_id)["candidates"], [])

        reply.write_bytes(clean)
        first = self.call("check", run_id, reply)
        self.assertEqual(first["counts"]["corrected_other"], 1)
        reply = self.reply(run_id, {row["id"]: row["after"] for row in GOLDEN})
        self.invalid("check", run_id, reply)
        second = self.call("check", run_id, reply, "--version", 2)
        self.assertEqual((second["coverage"], second["counts"]["wrong"], second["counts"]["still_right"]),
                         ("complete", 2, 2))
        summary = self.call("show", run_id)
        self.assertIsNone(summary["candidate"])
        self.assertEqual(summary["latest_candidate_id"], second["candidate_id"])
        self.assertEqual(self.call("show", run_id, "--candidate", first["candidate_id"])["candidate"], first)
        self.invalid("show", other_id, "--candidate", first["candidate_id"])

    def test_incomplete_candidate_recovers_only_from_original_reply(self):
        run_id = self.import_run()["run_id"]
        reply = self.reply(run_id, {row["id"]: row["expected"] for row in GOLDEN})
        clean = reply.read_bytes()
        grade = self.call("check", run_id, reply)
        run = self.root / "data" / "search-checks" / run_id
        marker = run / "candidate-1.pin"
        body = run / "candidate-1.json"
        original = body.read_bytes()
        self.assertEqual(marker.read_text(), grade["candidate_id"] + "\n")
        body.unlink()
        self.invalid("show", run_id, "--candidate", grade["candidate_id"])
        self.assertEqual(self.call("list")["unavailable_run_ids"], [run_id])
        reply.write_bytes(clean.replace(b'lamp-blue', b'lamp-red', 1))
        self.invalid("check", run_id, reply)
        reply.write_bytes(clean)
        self.assertEqual(self.call("check", run_id, reply), grade)
        self.assertEqual(body.read_bytes(), original)
        body.write_bytes(original.replace(b'lamp-blue', b'lamp-gold', 1))
        self.invalid("show", run_id)
        self.invalid("check", run_id, reply)
        body.write_bytes(original)
        marker.unlink()
        self.invalid("show", run_id)
        self.invalid("check", run_id, reply)

    def test_two_interrupted_candidates_recover_either_order(self):
        run_id = self.import_run()["run_id"]
        reply = self.reply(run_id, {row["id"]: row["expected"] for row in GOLDEN})
        version_one = reply.read_bytes()
        first = self.call("check", run_id, reply)
        reply = self.reply(run_id, {row["id"]: row["after"] for row in reversed(GOLDEN)})
        version_two = reply.read_bytes()
        second = self.call("check", run_id, reply, "--version", 2)
        run = self.root / "data" / "search-checks" / run_id
        bodies = {version: run / f"candidate-{version}.json" for version in (1, 2)}
        originals = {version: path.read_bytes() for version, path in bodies.items()}
        replies = {1: version_one, 2: version_two}
        grades = {1: first, 2: second}
        for first_slot, last_slot in ((1, 2), (2, 1)):
            with self.subTest(first_slot=first_slot):
                for body in bodies.values():
                    body.unlink()
                reply.write_bytes(replies[last_slot])
                self.invalid("check", run_id, reply, "--version", first_slot)
                self.assertFalse(bodies[first_slot].exists())
                reordered = json.loads(replies[first_slot])
                reordered["results"].reverse()
                reply.write_text(json.dumps(reordered), encoding="utf-8")
                self.invalid("check", run_id, reply, "--version", first_slot)
                self.assertEqual(bodies[first_slot].read_bytes(), originals[first_slot])
                self.invalid("show", run_id)
                reply.write_bytes(replies[last_slot])
                self.assertEqual(self.call("check", run_id, reply, "--version", last_slot), grades[last_slot])
                self.assertEqual(bodies[last_slot].read_bytes(), originals[last_slot])
                self.assertEqual(self.call("show", run_id)["latest_candidate_id"], second["candidate_id"])

    def test_malformed_saved_snapshot_does_not_hide_verified_runs(self):
        good = self.import_run()["run_id"]
        root = self.root / "data" / "search-checks"
        raw = json.dumps({"schema": "sidework.search-checks.snapshot.v1", "name": "\ud800", "rows": GOLDEN}).encode()
        bad = hashlib.sha256(raw).hexdigest()
        (root / bad).mkdir()
        (root / bad / "snapshot.json").write_bytes(raw)
        self.invalid("show", bad)
        listing = self.call("list")
        self.assertEqual([item["run_id"] for item in listing["runs"]], [good])
        self.assertEqual(listing["unavailable_run_ids"], [bad])

    def test_candidate_reopens_in_small_and_wide_terminals(self):
        run_id = self.import_run()["run_id"]
        reply = self.reply(run_id, {"lamp": "lamp-blue"})
        grade = self.call("check", run_id, reply)
        argv = ["show", run_id, "--candidate", grade["candidate_id"]]
        pipe = self.call(*argv)
        for cols, rows in ((34, 18), (95, 28)):
            with self.subTest(cols=cols, rows=rows):
                master, slave = pty.openpty()
                try:
                    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
                    with subprocess.Popen([sys.executable, "-IB", str(CLI), *argv], env=self.env,
                                          stdout=slave, stderr=subprocess.PIPE) as process:
                        os.close(slave)
                        slave = None
                        output = bytearray()
                        while select.select([master], [], [], 5)[0]:
                            try:
                                chunk = os.read(master, 4096)
                            except OSError as error:
                                if error.errno != errno.EIO:
                                    raise
                                break
                            if not chunk:
                                break
                            output.extend(chunk)
                        self.assertEqual(process.communicate(timeout=5)[1], b"")
                        self.assertEqual(process.returncode, 0)
                    self.assertEqual(json.loads(output), pipe)
                finally:
                    os.close(master)
                    if slave is not None:
                        os.close(slave)

    def test_accepted_rule_regrades_the_same_candidate_and_frozen_snapshot(self):
        rows = [
            {**GOLDEN[0], "alternatives": ["lamp-green"]},
            {**GOLDEN[1], "alternatives": ["kettle-glass"]},
            GOLDEN[2],
            {**GOLDEN[3], "alternatives": ["mug-glass"]},
        ]
        self.source.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        run_id = self.import_run()["run_id"]
        assignment = self.call("export", run_id)
        self.assertEqual(assignment["rows"], [{"id": row["id"], "query": row["query"]} for row in rows])
        reply = self.reply(run_id, {"lamp": "lamp-green", "kettle": "kettle-glass", "chair": "chair-pine"})
        graded = self.call("check", run_id, reply)
        path = self.root / "data" / "search-checks" / run_id
        original = {entry.name: entry.read_bytes() for entry in path.iterdir()}
        self.source.unlink()
        reply.unlink()

        selection = ["show", run_id, "--candidate", graded["candidate_id"]]
        target = self.call(*selection)
        accepted = self.call(*selection, "--rule", "accepted")
        self.assertEqual(self.call(*selection, "--rule", "target"), target)
        self.assertEqual(target["candidate"], graded)
        self.assertEqual((target["rule"], accepted["rule"]), ("target", "accepted"))
        self.assertEqual((target["before_matches"], target["after_matches"], target["total"]), (2, 2, 4))
        self.assertEqual((accepted["before_matches"], accepted["after_matches"], accepted["total"]), (3, 3, 4))
        self.assertEqual([row["outcome"] for row in accepted["rows"]],
                         ["lost", "stayed_right", "stayed_right", "gained"])
        self.assertEqual([row.get("alternatives") for row in accepted["rows"]],
                         [["lamp-green"], ["kettle-glass"], None, ["mug-glass"]])
        self.assertEqual(graded["matched"], 0)
        self.assertEqual(accepted["candidate"]["matched"], 2)
        self.assertEqual(accepted["candidate"]["rule"], "accepted")
        self.assertEqual([row["outcome"] for row in accepted["candidate"]["rows"]],
                         ["fixed_loss", "still_right", "new_regression", "missing"])
        for key in ("candidate_id", "run_id", "assignment_sha256", "version", "coverage", "total"):
            self.assertEqual(graded[key], accepted["candidate"][key])
        self.assertEqual(self.call("export", run_id), assignment)
        self.assertEqual({entry.name: entry.read_bytes() for entry in path.iterdir()}, original)
        (path / "snapshot.json").write_bytes(original["snapshot.json"].replace(b'lamp-green', b'lamp-black', 1))
        self.invalid(*selection, "--rule", "accepted")
        self.invalid(*selection)

    def test_alternatives_are_bounded_distinct_product_ids(self):
        values = ["other", [None], ["lamp-blue"], ["same", "same"], ["../file"],
                  [f"alternate-{i}" for i in range(101)]]
        for value in values:
            with self.subTest(value=str(value)[:40]):
                row = {**GOLDEN[0], "alternatives": value}
                self.source.write_text(json.dumps(row) + "\n", encoding="utf-8")
                self.invalid("import", self.source, "--name", "Catalog sample")
        self.assertEqual(self.call("list")["runs"], [])
        rows = [{**GOLDEN[0], "id": f"row-{i}", "alternatives": [f"{j:03d}-" + "a" * 60 for j in range(100)]}
                for i in range(100)]
        self.source.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        run = self.import_run()
        self.assertEqual((run["total"], len(run["rows"][0]["alternatives"])), (100, 100))

    def test_pair_discloses_only_selected_rows_and_the_active_rule(self):
        rows = [GOLDEN[0], {**GOLDEN[1], "alternatives": ["kettle-glass"]},
                {**GOLDEN[2], "alternatives": ["chair-walnut"]}, GOLDEN[3]]
        self.source.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        run_id = self.import_run()["run_id"]
        reply = self.reply(run_id, {"chair": "chair-pine", "kettle": "kettle-glass"})
        first = self.call("check", run_id, reply)
        reply = self.reply(run_id, {"chair": "chair-pine", "kettle": "kettle-steel"})
        second = self.call("check", run_id, reply, "--version", 2)
        self.source.unlink()
        reply.unlink()
        state = self.root / "data" / "search-checks" / run_id
        before = {path.name: path.read_bytes() for path in state.iterdir()}
        task = self.wire("export", run_id)
        self.invalid("pair", run_id, "--candidate", first["candidate_id"], "--rule", "target",
                     "--case=chair", "--pin=kettle")
        for grade, rule, alternates in ((first, "accepted", [["chair-walnut"], ["kettle-glass"]]),
                                        (second, "target", [[], []])):
            with self.subTest(rule=rule):
                command = ("pair", run_id, "--candidate", grade["candidate_id"], "--rule", rule,
                           "--case=chair", "--pin=kettle")
                raw = self.wire(*command)
                self.assertEqual(raw, self.wire(*command))
                packet = json.loads(raw)
                self.assertEqual(raw, (json.dumps(packet, ensure_ascii=False, sort_keys=True,
                                                 separators=(",", ":")) + "\n").encode())
                self.assertEqual(set(packet), {"schema", "label", "run_id", "candidate_id", "assignment_sha256",
                                               "version", "rule", "cases"})
                self.assertEqual(packet["schema"], "sidework.search-regression.v1")
                self.assertEqual(packet["label"], "Disclosed regression examples")
                self.assertEqual(packet["rule"], rule)
                self.assertEqual([packet[key] for key in ("run_id", "candidate_id", "assignment_sha256", "version")],
                                 [grade[key] for key in ("run_id", "candidate_id", "assignment_sha256", "version")])
                self.assertEqual(packet["cases"], [
                    {"role": "regression", "id": "chair", "query": "oak chair", "expected": "chair-oak",
                     "actual": "chair-pine", "alternatives": alternates[0], "outcome": "new_regression"},
                    {"role": "protected", "id": "kettle", "query": "steel kettle", "expected": "kettle-steel",
                     "actual": "kettle-glass" if rule == "accepted" else "kettle-steel",
                     "alternatives": alternates[1], "outcome": "still_right"},
                ])
        self.assertEqual(self.wire("export", run_id), task)
        self.assertEqual({path.name: path.read_bytes() for path in state.iterdir()}, before)

    def test_pair_refuses_wrong_role_crossed_candidate_and_changed_evidence(self):
        rows = [*GOLDEN, {"id": "spoon", "query": "wooden spoon", "expected": "spoon-wood",
                          "before": "spoon-silver", "after": "spoon-wood"}]
        self.source.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        run_id = self.import_run()["run_id"]
        other = self.call("import", self.source, "--name", "Other release")["run_id"]
        reply = self.reply(run_id, {"chair": "chair-oak", "kettle": "kettle-steel", "spoon": "spoon-silver"})
        grade = self.call("check", run_id, reply)
        cmd = ("pair", run_id, "--candidate", grade["candidate_id"], "--rule", "target")
        good = (*cmd, "--case=spoon", "--pin=kettle")
        self.assertEqual(self.call(*good)["cases"][0]["outcome"], "lost_win")
        self.invalid(*cmd, "--case=chair", "--pin=kettle")
        self.invalid(*cmd, "--case=mug", "--pin=kettle")
        self.invalid(*cmd, "--case=spoon", "--pin=chair")
        self.invalid(*cmd, "--case=spoon", "--pin=spoon")
        self.invalid(*cmd, "--case=spoon", "--pin=missing")
        self.invalid("pair", other, *good[2:])
        state = self.root / "data" / "search-checks" / run_id
        for name, label, replacement in (("snapshot.json", b"wooden spoon", b"silver spoon"),
                                         ("candidate-1.json", b"spoon-silver", b"spoon-copper")):
            path = state / name
            original = path.read_bytes()
            path.write_bytes(original.replace(label, replacement, 1))
            self.invalid(*good)
            path.write_bytes(original)
        self.assertEqual(self.call(*good)["cases"][0]["outcome"], "lost_win")


if __name__ == "__main__":
    unittest.main()
