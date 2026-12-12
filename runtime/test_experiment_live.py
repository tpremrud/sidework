"""Exercise the live contract without a provider, credential or network connection."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/experiments"


class Offline(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.folder = self.root / "two statements"
        shutil.copytree(EXAMPLES, self.folder, ignore=shutil.ignore_patterns("results"))
        self.path = self.folder / "refunds-archil.yaml"
        self.env = {"HOME": str(self.root), "PATH": os.environ["PATH"],
                    "SIDEWORK_DATA_DIR": str(self.root / "data")}

    def cli(self, *args, error=None):
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "runtime/sidework.py"), "experiment", *args],
                              env=self.env, capture_output=True, text=True, timeout=10)
        if error is not None:
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn("never-reveal", proc.stdout + proc.stderr)
            self.assertIn(error, json.loads(proc.stderr)["error"])
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)


class Review(Offline):
    def test_plan_has_no_saved_answer_and_no_implicit_credential(self):
        p = self.cli("preview", self.path)
        self.assertEqual(p["case_ids"], ["2024-06-12"])
        self.assertEqual((p["jobs"], p["model_calls"], p["cost_usd"]), (2, 2, "1.20"))
        self.assertEqual(p["spec"]["dataset"]["disk"], "demo")
        self.assertEqual(p["hashes"]["note"], "0de717df7795f1b2534068e95025d6182ef09da23e12570ea43294a1973ce22b")
        self.assertEqual(p["digest"], self.cli("preview", self.path)["digest"])
        self.assertNotIn("saved_answers", json.dumps(p))
        self.assertNotIn("reference", json.dumps(p))
        self.assertFalse((self.folder / "results").exists())
        self.cli("confirm", self.path, "--digest", p["digest"], "--key", uuid4().hex, error="reservation")
        self.assertFalse((self.root / "data/runtime/controller.sqlite").exists())

    def test_unreviewed_variations_do_not_enter_the_queue(self):
        text = self.path.read_text()
        for a, b, error in [
            ("disk: demo", "disk: demo\n  path: local.jsonl", "dataset"),
            ("disk: demo", "disk: guessed", "Disk"),
            ("cases: 1", "cases: 10", "prepared"),
            ("cases: 1", "cases: 2", "max_jobs"),
            ("cases: 1", "cases: true", "cases"),
            ("max_jobs: 2", "max_jobs: 1", "max_jobs"),
            ('"1.20"', '"0.01"', "cost"),
            ('"1.20"', '"NaN"', "cost"),
            ('"1.20"', '1.20', "YAML"),
            ("retries_per_job: 0", "retries_per_job: 1", "retries"),
            ("timeout_seconds: 285", "timeout_seconds: 300", "timeout"),
            ("max_parallel: 2", "max_parallel: 12", "parallel"),
            ("archil-exec", "local", "backend"),
            ("{{source_rows}}", "{{answers}}", "prompt"),
            ("{{case_id}}", "$HOME", "prompt"),
            ("{{source_rows}}", "run $(cat /etc/passwd) {{source_rows}}", "prompt"),
            ("{{source_rows}}", "https://example.com {{source_rows}}", "prompt"),
            ("{{source_rows}}", "sk-proj-never-reveal {{source_rows}}", "credential"),
            ("{{source_rows}}", "Bearer never-reveal {{source_rows}}", "credential"),
            ("analyst-v1", "../answer", "note"),
            ("development.json", "../../answer.json", "manifest"),
            ("qwen2.5-7b-instruct-q4-k-m-v1", "other", "model"),
            ("refund-citations-v1", "refund-numbers-v1", "grader"),
        ]:
            with self.subTest(change=b[:22]):
                self.path.write_text(text.replace(a, b))
                self.cli("preview", self.path, error=error)
        self.assertFalse((self.folder / "results").exists())
        self.assertFalse((self.root / "data/runtime/controller.sqlite").exists())

    def test_note_packet_and_catalog_are_immutable(self):
        p = self.cli("preview", self.path)
        for name in ("development.json", "analyst-v1.md", "2024-06-12.json"):
            entry = self.folder / "treasury" / name
            saved = entry.read_bytes()
            entry.write_bytes(saved + b" ")
            self.cli("preview", self.path, error="changed")
            entry.write_bytes(saved)
        self.path.write_text(self.path.read_text().replace("Count repeated", "Count duplicate"))
        self.cli("confirm", self.path, "--digest", p["digest"], "--key", uuid4().hex, error="Inputs changed")
        self.assertFalse((self.folder / "results").exists())


class ReferenceChecks(Offline):
    def test_rejects_wrong_numbers_evidence_and_broken_output_separately(self):
        from experiment_verifier import check
        for day, amounts in [("2024-06-12", (1290, 66, 1356)), ("2025-04-16", (9108, 168, 9276))]:
            case = json.loads((self.folder / "treasury" / (day + ".json")).read_bytes())
            cells = [{"row": r["id"], "column": "today", "value": r["cells"]["today"]} for r in case["rows"]
                     if r["id"].endswith(("_EFT", "_CHECK"))]
            good = {"numbers": dict(zip(("eft", "checks", "issued"), amounts)), "evidence": cells}
            grade = check(case, json.dumps(good))
            self.assertTrue(grade["passed"])
            self.assertEqual(grade["reference"], good["numbers"])
            self.assertTrue(check(case, json.dumps({**good, "evidence": cells[::-1]}))["passed"])
            for bad in (dict(issued=0), dict(checks=True), dict(eft="1290"), dict(issued=amounts[2] + amounts[0])):
                g = check(case, json.dumps({**good, "numbers": {**good["numbers"], **bad}}))
                self.assertFalse(g["passed"] or g["numbers_ok"])
                self.assertTrue(g["evidence_ok"])
            for bad in (cells[:-1], cells + [cells[0]], cells[:1] * 6, cells + [None],
                        [dict(cells[0], value=-1), *cells[1:]], [dict(cells[0], value="224"), *cells[1:]],
                        [dict(cells[0], row="II_CBP"), *cells[1:]], [dict(cells[0], column="mtd"), *cells[1:]]):
                g = check(case, json.dumps({**good, "evidence": bad}))
                self.assertFalse(g["passed"] or g["evidence_ok"])
                self.assertTrue(g["numbers_ok"])
            for raw in ("", "{}", "[]", "null", '{"numbers":{},"numbers":{},"evidence":[]}', 'unfinished'):
                with self.assertRaises(ValueError):
                    check(case, raw)
            changed = deepcopy(case)
            changed["rows"].append(case["rows"][0])
            with self.assertRaises(ValueError):
                check(changed, json.dumps(good))
            changed = deepcopy(case)
            changed["rows"][1]["cells"]["today"] += 1
            with self.assertRaises(ValueError):
                check(changed, json.dumps(good))


class Approved(Offline):
    def setUp(self):
        super().setUp()
        import experiment_release as authorization
        from unittest.mock import patch
        from experiment_plan import plan
        self.reservation = authorization.Release
        self.policy = self.root / "private-operator"
        self.policy.mkdir(mode=0o700)
        self.grant = self.policy / "release.json"
        self.env.update(SIDEWORK_EXPERIMENT_RELEASE=str(self.grant),
                        ARCHIL_REGION="aws-us-east-1", SIDEWORK_ARCHIL_DISK_ID="isolated-fixture")
        ctx = patch.dict(os.environ, self.env, clear=True)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.manifest, self.cases = plan(self.path)
        self.document = {
            "version": 1, "prefix": "offline-test-only-1234", "plan": self.manifest["digest"],
            "target": authorization.target_digest(), "alias": "demo", "disk_name": "fixture",
            "region": self.env["ARCHIL_REGION"], "max_cost_usd": "1.20",
            "expires_at": "2099-01-01T00:00:00+00:00", "limits": self.manifest["limits"],
            "checkpoint_after_save": True,
        }
        self.write_document()
        self.home = self.root / "data/runtime"

    def write_document(self, **changes):
        self.grant.write_text(json.dumps({**self.document, **changes}))
        self.grant.chmod(0o600)


class ReleaseChecks(Approved):
    def test_expiry_target_cost_and_tampering_fail_before_dispatch(self):
        for change in (dict(max_cost_usd="1.19"), dict(expires_at="2000-01-01T00:00:00Z"),
                       dict(plan="old"), dict(alias="other"), dict(target="other"),
                       dict(prefix="../outside"), dict(limits={}), dict(region="aws-other")):
            self.write_document(**change)
            with self.assertRaises(ValueError):
                self.reservation(self.manifest)
        self.write_document()
        self.grant.chmod(0o644)
        with self.assertRaises(ValueError):
            self.reservation(self.manifest)
        self.write_document()
        os.environ["SIDEWORK_ARCHIL_DISK_ID"] = "other"
        with self.assertRaises(ValueError):
            self.reservation(self.manifest)
        self.assertFalse((self.policy / "ledger.json").exists())

    def test_one_reservation_across_libraries_and_repeated_keys(self):
        from concurrent.futures import ThreadPoolExecutor
        from experiment_store import submit
        approval = self.reservation(self.manifest)
        approval.initialize()
        approval.transition("staging", "ready")
        key = uuid4().hex

        def confirm(target):
            return approval.claim(target, key)

        with ThreadPoolExecutor(2) as pool:
            runs = list(pool.map(confirm, [self.home, self.home]))
        self.assertEqual(runs[0], runs[1])
        with self.assertRaises(ValueError):
            confirm(self.root / "other/runtime")
        with self.assertRaises(ValueError):
            approval.claim(self.home, uuid4().hex)
        first = submit(self.home, self.manifest, self.cases, key, approved_id=runs[0])
        again = submit(self.home, self.manifest, self.cases, key, approved_id=runs[0])
        self.assertEqual((first, again), ((runs[0], True), (runs[0], False)))
        with self.assertRaises(ValueError):
            approval.initialize()
        self.write_document(prefix="another-namespace")
        with self.assertRaises(ValueError):
            self.reservation(self.manifest).read()

    def test_missing_ledger_does_not_reopen_a_used_grant(self):
        a = self.reservation(self.manifest)
        a.initialize()
        a.ledger.unlink()
        with self.assertRaises(ValueError):
            self.reservation(self.manifest).initialize()

    def test_lost_acknowledgment_holds_the_slot_and_forbids_resend(self):
        a = self.reservation(self.manifest)
        a.initialize()
        a.transition("staging", "ready")
        run = a.claim(self.home, uuid4().hex)
        a.bound(self.home, run)
        a.intent("producer-0")
        retry = self.reservation(self.manifest)
        self.assertEqual(retry.read()["calls"]["producer-0"]["status"], "sending")
        with self.assertRaises(ValueError):
            retry.intent("producer-0")
        with self.assertRaises(ValueError):
            retry.bound(self.home, uuid4().hex)
        with self.assertRaises(ValueError):
            retry.intent("producer-2")
        with self.assertRaises(ValueError):
            retry.ensure_stopped()
        retry.record("producer-0", "unknown")
        with self.assertRaises(ValueError):
            retry.intent("producer-0")
        self.assertEqual(len(retry.read()["calls"]), 1)


class SavedPair(Offline):
    def test_june_misses_from_public_amounts_and_row_choices(self):
        """Reconstruct the two error patterns using the public source, without provider outputs."""
        from experiment_verifier import check

        case = json.loads((self.folder / "treasury/2024-06-12.json").read_bytes())
        cells = {r["id"]: r["cells"]["today"] for r in case["rows"]}
        rows = ["II_BUS_EFT", "II_IND_EFT", "V_BUS_EFT", "V_IND_EFT", "V_BUS_CHECK", "V_IND_CHECK"]
        repeated = ["II_BUS_EFT" if row == "V_BUS_EFT" else row for row in rows]

        def reconstruct(eft, cited):
            numbers = {"eft": eft, "checks": 66, "issued": eft + 66}
            evidence = [{"row": key, "column": "today", "value": cells[key]} for key in cited]
            return check(case, json.dumps({"numbers": numbers, "evidence": evidence}))

        documents = reconstruct(1330, repeated)
        note = reconstruct(1300, rows)
        self.assertEqual(documents["citation_issues"], ["Duplicate row", "Missing daily cells"])
        self.assertEqual((documents["correct_cells"], note["correct_cells"]), (5, 6))
        self.assertFalse(documents["evidence_ok"])
        self.assertTrue(note["evidence_ok"])
        for result in (documents, note):
            self.assertEqual(result["reference"], {"eft": 1290, "checks": 66, "issued": 1356})
            self.assertFalse(result["numbers_ok"])
            self.assertFalse(result["passed"])
        # Calculation can repair the arithmetic. It cannot supply a missing citation.
        self.assertFalse(reconstruct(1290, repeated)["passed"])
        self.assertTrue(reconstruct(1290, rows)["passed"])


class ProofChecks(Offline):
    def test_saved_answers_cannot_change_conditions_or_share_workers(self):
        from experiment_plan import plan
        from experiment_catalog import assignment
        from experiment_verifier import verify, batch
        from worker import digest, encoded
        manifest, cases = plan(self.path)
        run = uuid4().hex
        expected, outputs = {}, {}
        for slot in range(2):
            request, fingerprints = assignment(manifest, cases[0], run, slot)
            self.assertFalse({"reference", "saved_answers", "answer", "note"} & set(json.loads(request)))
            self.assertEqual(fingerprints["request_sha"], digest(request))
            self.assertEqual(fingerprints["note_sha"], None if slot == 0 else manifest["hashes"]["note"])
            expected[str(slot)] = fingerprints
            outputs[str(slot)] = encoded(dict(**fingerprints, raw="{}", error=None, worker=str(slot) * 64,
                                              start_ns=10, end_ns=50, model_calls=1))
        self.assertNotEqual(expected["0"]["prompt_sha"], expected["1"]["prompt_sha"])
        doc = {"case": cases[0], "expected": expected}
        records = batch(doc, outputs, "a" * 64)
        self.assertIsNone(records["entries"]["0"]["grade"])
        self.assertEqual(records["entries"]["1"]["sha256"], digest(outputs["1"]))
        for altered in ({"0": outputs["1"], "1": outputs["0"]}, {"0": outputs["0"]},
                        dict(outputs, foreign=outputs["0"])):
            with self.assertRaises(ValueError):
                batch(doc, altered, "a" * 64)
        for k, value in dict(prompt_sha="b" * 64, note_sha="b" * 64, request_sha="b" * 64, worker="oops",
                             start_ns=51, end_ns=10, model_calls=True, raw=[], error="secret").items():
            with self.subTest(k=k), self.assertRaises(ValueError):
                verify(cases[0], encoded({**json.loads(outputs["0"]), k: value}), expected["0"])
        with self.assertRaises(ValueError):
            verify(cases[0], outputs["0"], assignment(manifest, cases[0], uuid4().hex, 0)[1])
        with self.assertRaises(ValueError):
            batch(doc, outputs, "0" * 64)
        with self.assertRaises(ValueError):
            batch(doc, {**outputs, "1": encoded(dict(json.loads(outputs["1"]), worker="0" * 64))}, "a" * 64)


class Confirmation(Approved):
    def setUp(self):
        super().setUp()
        self.approval = self.reservation(self.manifest)
        self.approval.initialize()
        self.approval.intent("stage")
        self.approval.record("stage", "completed", output="verified")
        self.approval.transition("staging", "ready")

    def confirmed_request(self):
        from experiment_cli import command
        from unittest.mock import patch
        override = patch("experiment_transport.prerequisites")
        override.start()
        self.addCleanup(override.stop)
        args = ["confirm", str(self.path), "--digest", self.manifest["digest"], "--key", uuid4().hex,
                "--approve-live", self.approval.binding]
        return command, args

    def test_database_failure_does_not_consume_the_reserved_run(self):
        from unittest.mock import patch
        command, args = self.confirmed_request()
        with patch("experiment_cli.launch") as launch:
            with patch("experiment_cli.submit", side_effect=OSError("no disk space")), self.assertRaises(ValueError):
                command(args, self.home)
            self.assertEqual(self.approval.read()["phase"], "ready")
            self.assertEqual(command(["list"], self.home), [])
            launch.assert_not_called()

    def test_interrupted_ledger_commit_requires_same_library_and_reservation(self):
        from unittest.mock import patch
        command, args = self.confirmed_request()
        with patch("experiment_cli.launch") as launch:
            with patch("experiment_release.os.replace", side_effect=SystemExit(77)), self.assertRaises(SystemExit):
                command(args, self.home)
            self.assertEqual(self.approval.read()["phase"], "ready")
            saved, = command(["list"], self.home)
            run = saved["id"]
            self.assertEqual((saved["status"], saved["graded"]), ("queued", 0))
            self.assertNotIn(args[5], json.dumps(command(["show", run], self.home)))
            with self.assertRaises(ValueError):
                command(["resume", run], self.root / "other/runtime")
            other = self.root / "other-approval"
            other.mkdir(mode=0o700)
            path = other / "release.json"
            path.write_text(json.dumps({**self.document, "prefix": "other-reservation-5678"}))
            path.chmod(0o600)
            with patch.dict(os.environ, SIDEWORK_EXPERIMENT_RELEASE=str(path)):
                changed = self.reservation(self.manifest)
                changed.initialize()
                changed.intent("stage")
                changed.record("stage", "completed", output="verified")
                changed.transition("staging", "ready")
                with self.assertRaisesRegex(ValueError, "reservation"):
                    command(["resume", run], self.home)
                self.assertEqual(changed.read()["phase"], "ready")
            launch.assert_not_called()
            self.assertEqual(command(["resume", run], self.home), {"id": run})
            self.assertEqual(self.approval.read()["run"], run)
            self.assertFalse(command(args, self.home)["created"])
            launch.assert_called_once_with(self.home, run)
            self.assertEqual(list(self.approval.read()["calls"]), ["stage"])

    def test_resume_cannot_act_on_a_screen_from_an_earlier_step(self):
        from unittest.mock import patch
        command, args = self.confirmed_request()
        with patch("experiment_cli.launch") as launch:
            run = command(args, self.home)["id"]
            launch.reset_mock()
            cursor = command(["show", run], self.home)["cursor"]
            for observed in (f"running:{cursor}", f"queued:{cursor - 1}"):
                with self.assertRaisesRegex(ValueError, "changed"):
                    command(["resume", run, "--if-current", observed], self.home)
            launch.assert_not_called()
            command(["resume", run, "--if-current", f"queued:{cursor}"], self.home)
            launch.assert_called_once_with(self.home, run)

    def test_early_work_before_claim_still_requires_the_original_confirmation(self):
        from unittest.mock import patch
        command, args = self.confirmed_request()
        with patch("experiment_cli.launch") as launch, patch("experiment_remote.connection") as connect:
            with patch("experiment_release.os.replace", side_effect=SystemExit(77)), self.assertRaises(SystemExit):
                command(args, self.home)
            run = command(["list"], self.home)[0]["id"]
            command(["work", run], self.home)
            failed = command(["show", run], self.home)
            self.assertEqual(failed["status"], "interrupted")
            self.assertTrue(all(j["state"] == "queued" and not j["attempt"] for j in failed["jobs"]))
            self.assertEqual(self.approval.read()["phase"], "ready")
            launch.assert_not_called()
            connect.assert_not_called()
            command(["resume", run], self.home)
            self.assertEqual(self.approval.read().get("run"), run)
            launch.assert_called_once_with(self.home, run)
            self.assertEqual(list(self.approval.read()["calls"]), ["stage"])

    def test_cancel_during_interrupted_registration_starts_no_providers(self):
        from experiment_executor import work
        from unittest.mock import patch
        command, args = self.confirmed_request()
        with patch("experiment_cli.launch") as launch, patch("experiment_remote.connection") as connect:
            with patch("experiment_release.os.replace", side_effect=SystemExit(77)), self.assertRaises(SystemExit):
                command(args, self.home)
            run = command(["list"], self.home)[0]["id"]
            command(["cancel", run], self.home)
            launch.assert_called_once_with(self.home, run)
            work(self.home, run)
            result = command(["show", run], self.home)
            self.assertEqual(result["status"], "canceled")
            self.assertEqual([j["attempt"] for j in result["jobs"]], [0, 0])
            self.assertEqual(self.approval.read()["phase"], "ready")
            self.assertEqual(list(self.approval.read()["calls"]), ["stage"])
            connect.assert_not_called()

    def test_concurrent_live_confirmations_share_one_queue_and_launch(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        command, args = self.confirmed_request()
        with patch("experiment_cli.launch") as launch, ThreadPoolExecutor(max_workers=2) as pool:
            requests = list(pool.map(lambda _: command(args, self.home), range(2)))
            self.assertEqual(requests[0]["id"], requests[1]["id"])
            self.assertEqual(sorted(r["created"] for r in requests), [False, True])
            self.assertEqual(len(command(["list"], self.home)), 1)
            launch.assert_called_once_with(self.home, requests[0]["id"])
            self.assertEqual(list(self.approval.read()["calls"]), ["stage"])

    def test_lost_confirmation_reply_reopens_the_original_queue(self):
        from unittest.mock import patch
        command, args = self.confirmed_request()
        with patch("experiment_cli.launch", side_effect=SystemExit(77)), self.assertRaises(SystemExit):
            command(args, self.home)
        saved, = command(["list"], self.home)
        self.assertEqual(saved["id"], self.approval.read()["run"])
        with patch("experiment_cli.launch") as launch:
            self.assertEqual(command(args, self.home), {"id": saved["id"], "created": False})
            launch.assert_not_called()
            command(["resume", saved["id"]], self.home)
            launch.assert_called_once_with(self.home, saved["id"])

    def test_live_confirmation_is_fresh_scoped_and_separate_from_preview(self):
        from experiment_cli import command
        from unittest.mock import patch
        args = ["confirm", str(self.path), "--digest", self.manifest["digest"], "--key", uuid4().hex]
        with patch("experiment_transport.prerequisites") as check, patch("experiment_cli.launch") as launch:
            preview = command(["preview", str(self.path)], self.home)
            self.assertEqual(preview["availability"]["approval"], self.approval.binding)
            self.assertTrue(preview["availability"]["checkpoint"])
            self.assertEqual(preview["digest"], self.manifest["digest"])
            self.assertEqual(self.approval.read()["phase"], "ready")
            with self.assertRaises(ValueError):
                command(args, self.home)
            with self.assertRaises(ValueError):
                command(args + ["--approve-live", "old"], self.home)
            with self.assertRaises(ValueError):
                command(args + ["--approve-live", self.approval.binding, "--queue-only"], self.home)
            check.side_effect = PermissionError()
            self.assertFalse(command(["preview", str(self.path)], self.home)["availability"]["ready"])
            with self.assertRaises(ValueError):
                command(args + ["--approve-live", self.approval.binding], self.home)
            self.assertFalse(self.home.exists())
            launch.assert_not_called()
            check.side_effect = None
            approved = args + ["--approve-live", self.approval.binding]
            first = command(approved, self.home)
            second = command(approved, self.home)
            self.assertEqual(first["id"], second["id"])
            self.assertEqual((first["created"], second["created"]), (True, False))
            launch.assert_called_once_with(self.home, first["id"])
            self.assertFalse(command(["preview", str(self.path)], self.home)["availability"]["ready"])
            with self.assertRaises(ValueError):
                command([uuid4().hex if x == args[-1] else x for x in approved], self.home)
            self.assertNotIn("availability", command(["show", first["id"]], self.home)["manifest"])

    def test_changed_plan_or_unverified_staging_never_launches(self):
        from experiment_cli import command
        from unittest.mock import patch
        args = ["confirm", str(self.path), "--digest", self.manifest["digest"], "--key", uuid4().hex,
                "--approve-live", self.approval.binding]
        with patch("experiment_transport.prerequisites"), patch("experiment_cli.launch") as launch:
            with self.approval.update() as state:
                state["calls"]["stage"]["output"] = "partial"
            with self.assertRaises(ValueError):
                command(args, self.home)
            self.assertEqual(self.approval.read()["phase"], "ready")
            with self.approval.update() as state:
                state["calls"]["stage"]["output"] = "verified"
            self.path.write_text(self.path.read_text().replace("Count repeated", "Count duplicate"))
            with self.assertRaises(ValueError):
                command(args, self.home)
            self.assertEqual(self.approval.read()["phase"], "ready")
            launch.assert_not_called()

class Hosted(Offline):
    def test_switching_to_luna_high_builds_only_controller_request_data(self):
        from experiment_plan import plan
        from experiment_responses import requests
        from worker import digest, encoded
        path = self.folder / "refunds-luna.yaml"
        live, _ = plan(self.path)
        hosted, cases = plan(path)
        captured = requests(hosted["spec"], cases, path.parent)
        self.assertEqual(len(captured), 2)
        self.assertEqual(hosted["case_ids"], live["case_ids"])
        self.assertEqual(hosted["hashes"]["cases"], live["hashes"]["cases"])
        self.assertEqual(hosted["spec"]["compute"]["backend"], "local")
        self.assertFalse(hosted["inference"]["enabled"])
        self.assertEqual(hosted["inference"]["request_hashes"], [digest(encoded(r)) for r in captured])
        for slot, item in enumerate(captured):
            self.assertEqual((item["method"], item["url"]), ("POST", "https://api.openai.com/v1/responses"))
            body = item["json"]
            self.assertEqual(body["model"], "gpt-6-luna")
            self.assertEqual(body["reasoning"], {"effort": "high"})
            self.assertFalse(body["store"])
            self.assertEqual(body["max_output_tokens"], 8192)
            self.assertEqual("Earlier analyst note" in body["input"], slot == 1)
            for forbidden in ("api_key", "Authorization", "reference", "saved_answers", "2025-04-16",
                              "sha256", "temperature", "reasoning_effort", "<|im_start|>"):
                self.assertNotIn(forbidden, json.dumps(item))
        self.cli("confirm", path, "--digest", hosted["digest"], "--key", uuid4().hex, error="OpenAI")
        self.assertFalse((self.folder / "results").exists())
        self.assertFalse((self.root / "data/runtime/controller.sqlite").exists())

    def test_hosted_caps_model_or_effort_cannot_fall_back(self):
        path = self.folder / "refunds-luna.yaml"
        text = path.read_text()
        for old, new, reason in [('high', 'low', 'Luna'), ('gpt-6-luna', 'other', 'Luna'),
                                 ('8192', '1000000', 'output'), ('"0.10"', '"20.01"', 'OpenAI'),
                                 ('"0.10"', '"0.01"', 'OpenAI'), ('backend: local', 'backend: archil-exec', 'local'),
                                 ('retries_per_job: 0', 'retries_per_job: 1', 'retries')]:
            self.assertIn(old, text)
            path.write_text(text.replace(old, new))
            self.cli("preview", path, error=reason)
