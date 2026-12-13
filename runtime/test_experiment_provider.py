"""Prove the product's one-shot controller against an intercepted transport only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch
from uuid import uuid4

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from experiment_provider import serve
from experiment_store import controller_present, database
from test_experiment_live import Offline
from worker import digest, encoded


class ControllerFixture(Offline):
    def setUp(self):
        super().setUp()
        self.path = self.folder / "refunds-luna.yaml"
        self.home = self.root / "data/runtime"
        self.unexpected = []

    def no_send(self, body, key):
        self.unexpected.append(digest(body))
        raise AssertionError("Unexpected transport call")

    def tearDown(self):
        self.assertEqual(self.unexpected, [])

    def active(self, proc=None):
        for _ in range(24):
            ready = self.cli("preview", self.path)
            if ready["availability"]["ready"]:
                return ready["availability"]["approval"]
            if proc and proc.poll() is not None:
                self.fail(proc.communicate())
            time.sleep(.05)
        self.fail("Controller did not arm")

    def grant(self, offer, plan):
        return ["confirm", self.path, "--digest", plan["digest"], "--key", uuid4().hex,
                "--approve-openai", offer]

    @contextmanager
    def armed(self, intercept, seconds=8):
        plan = self.cli("preview", self.path)
        reservation = uuid4().hex
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(serve, self.home, self.path, plan["digest"], reservation,
                                 "0.10", "never-reveal", transport=intercept, wait_seconds=seconds)
            offer = self.active()
            try:
                yield offer, self.grant(offer, plan), future, reservation
            finally:
                if not future.done():
                    future.result(timeout=10)
        self.assertFalse(controller_present(self.home, offer))

    def assert_private(self):
        self.assertFalse(any(b"never-reveal" in p.read_bytes() for p in self.root.rglob("*") if p.is_file()))


class Profile(ControllerFixture):
    def test_exact_requests_are_inspectable_before_any_confirmation(self):
        plan = self.cli("preview", self.path)
        packets = self.cli("requests", self.path, "--digest", plan["digest"])
        self.assertEqual(len(packets), 2)
        self.assertEqual(plan["model_calls"], 0)
        self.assertFalse(plan["inference"]["enabled"])
        self.assertEqual(plan["inference"]["estimated_cents"], 2)
        self.assertEqual(plan["inference"]["max_openai_usd"], "0.10")
        self.assertFalse(self.home.exists())
        self.assertFalse((self.folder / "results").exists())
        for i, row in enumerate(packets):
            body = row["json"]
            self.assertEqual(row["id"], f"job-{i+1}")
            self.assertEqual(row["url"], "https://api.openai.com/v1/responses")
            self.assertEqual(row["body_sha256"], digest(encoded(body)))
            self.assertEqual(body["model"], "gpt-6-luna")
            self.assertEqual(body["reasoning"], {"effort": "high"})
            self.assertEqual(body["service_tier"], "default")
            self.assertEqual(body["store"], False)
            self.assertEqual(body["tools"], [])
            self.assertEqual(body["max_output_tokens"], 8192)
            schema = body["text"]["format"]
            self.assertEqual((schema["type"], schema["strict"]), ("json_schema", True))
            fields = schema["schema"]
            self.assertEqual(set(fields["required"]), {"numbers", "evidence"})
            numbers, cells = fields["properties"]["numbers"], fields["properties"]["evidence"]["items"]
            self.assertEqual(set(cells["required"]), {"row", "column", "value"})
            self.assertEqual(set(numbers["required"]), {"eft", "checks", "issued"})
            self.assertTrue(all(t["additionalProperties"] is False for t in (fields, cells, numbers)))
            self.assertEqual("Earlier analyst note" in body["input"], bool(i))
            self.assertNotIn("answer key", body["input"])
            self.assertNotIn("2025-04-16", body["input"])
        self.path.write_text(self.path.read_text() + "\n")
        self.cli("requests", self.path, "--digest", plan["digest"], error="Inputs changed")

    def test_only_the_fixed_key_reference_is_consumed_in_the_foreground(self):
        from experiment_provider import main
        fake = {"OPENAI_API_KEY": "never-reveal"}
        argv = ["controller", self.path.as_posix(), "--digest", "0"*64, "--reservation", uuid4().hex,
                "--limit-usd", "0.10", "--key-ref", "UNTRUSTED"]
        with patch("experiment_provider.os.environ", fake), patch("sys.argv", argv), \
                patch("experiment_provider.serve") as serve_mock, patch("sidework.home_path", return_value=self.home):
            with self.assertRaises(SystemExit), patch("sys.stderr", new=StringIO()):
                main()
            self.assertEqual(fake, {"OPENAI_API_KEY": "never-reveal"})
            serve_mock.assert_not_called()
            argv[-1] = "OPENAI_API_KEY"
            main()
            self.assertEqual(fake, {})
            serve_mock.assert_called_once()
            self.assertEqual(serve_mock.call_args.args[-1], "never-reveal")

    def test_only_a_fresh_confirmation_can_trigger_the_two_intercepted_requests(self):
        preview = self.cli("preview", self.path)
        sent = []

        def intercept(body, key):
            self.assertEqual(key, "never-reveal")
            sent.append(json.loads(body))
            return response(len(sent))

        with self.armed(intercept) as (offer, action, future, _):
            ready = self.cli("preview", self.path)
            self.assertEqual(sent, [])
            self.assertEqual(ready["digest"], preview["digest"])
            self.assertEqual(ready["availability"]["mode"], "intercepted")
            self.assertTrue(ready["inference"]["enabled"])
            self.assertIn("intercepted", ready["inference"]["reason"].lower())
            self.assertIn("reserved", ready["inference"]["cancellation_policy"])
            self.assertEqual(ready["order"], [0, 1])
            self.assertEqual(self.cli("list"), [])
            args = action[:-2]
            self.cli(*args, error="OpenAI")
            self.cli(*args, "--approve-openai", uuid4().hex, error="Reservation")
            self.assertEqual(sent, [])
            run = self.cli(*action)
            self.assertEqual(run["id"], offer)
            self.assertTrue(run["created"])
            future.result(timeout=5)
        packets = self.cli("requests", self.path, "--digest", preview["digest"])
        self.assertEqual(sent, [p["json"] for p in packets])
        result = self.cli("show", run["id"])
        self.assertEqual(result["backend"], "intercepted")
        self.assertEqual(result["manifest"]["order"], [0, 1])
        self.assertIsNone(result["manifest"]["order_seed"])
        self.assertEqual((result["status"], result["graded"], result["passed"]), ("complete", 2, 0))
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual([(j["numbers_ok"], j["evidence_ok"]) for j in result["jobs"]],
                         [(True, False), (False, True)])
        self.assertEqual(result["jobs"][0]["record"]["usage"]["reasoning_tokens"], 30)
        self.assertFalse(self.cli(*action)["created"])
        self.assertFalse(self.cli("preview", self.path)["availability"]["ready"])
        self.path.unlink()
        self.cli("resume", run["id"])
        self.cli("work", run["id"])
        self.assertEqual(self.cli("show", run["id"]), result)
        review = self.cli("preview-regrade", run["id"])
        self.assertEqual(self.cli("regrade", run["id"], "--digest", review["digest"])["passed"], 1)
        self.assert_private()
        self.assertEqual(len(sent), 2)


def response(slot):
    """Synthetic outcomes. First has a repeated row. Second has a wrong total."""
    keys = ["II_BUS_EFT", "II_IND_EFT", "V_BUS_EFT", "V_IND_EFT", "V_BUS_CHECK", "V_IND_CHECK"]
    if slot == 1:
        keys[2] = keys[0]
    citations = [{"row": name, "column": "today", "value": n}
                 for name, n in zip(keys, (224, 1066, 224, 1066, 29, 37))]
    answer = {"numbers": {"eft": 1290, "checks": 66, "issued": 1356 if slot == 1 else 1357},
              "evidence": citations}
    return 200, encoded({
        "id": "example-" + str(slot), "model": "gpt-6-luna", "status": "completed", "service_tier": "default",
        "store": False, "reasoning": {"effort": "high"},
        "usage": {"input_tokens": 700, "output_tokens": 235, "total_tokens": 935,
                  "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 30}},
        "output": [{"type": "reasoning"}, {"type": "message", "status": "completed", "role": "assistant",
                    "content": [{"type": "output_text", "text": json.dumps(answer)}]}]})

class StopAndReturn(ControllerFixture):
    def test_killed_before_approval_retires_only_that_offer_and_burns_its_reservation(self):
        plan = self.cli("preview", self.path)
        reservation = uuid4().hex
        code = ("import sys;sys.path.insert(0,sys.argv[1]);"
                "from experiment_provider import serve;from sidework import home_path;"
                "serve(home_path(),*sys.argv[2:],'0.10','synthetic',transport=lambda *_:sys.exit(90))")
        with subprocess.Popen([sys.executable, "-IB", "-c", code, str(Path(__file__).parent),
                               self.path, plan["digest"], reservation], env=self.env) as proc:
            try:
                abandoned = self.active(proc)
                stale = self.grant(abandoned, plan)
            finally:
                proc.kill()
                proc.wait(timeout=4)
        self.assertFalse(self.cli("preview", self.path)["availability"]["ready"])
        self.cli(*stale, error="Reservation")
        with self.assertRaisesRegex(ValueError, "already used"):
            serve(self.home, self.path, plan["digest"], reservation, "0.10", "never-reveal", transport=self.no_send)
        with self.armed(self.no_send) as (current, _, future, _):
            self.assertNotEqual(current, abandoned)
            self.cli(*stale, error="Reservation")
            self.cli("disarm", abandoned, "--digest", plan["digest"], error="Reservation")
            with self.assertRaisesRegex(ValueError, "active controller"):
                serve(self.home, self.path, plan["digest"], uuid4().hex, "0.10", "never-reveal", transport=self.no_send)
            self.assertEqual(self.active(), current)
            self.cli("disarm", current, "--digest", plan["digest"])
            self.assertEqual(future.result(timeout=3)["sent"], 0)
        with self.assertRaisesRegex(ValueError, "already used"):
            serve(self.home, self.path, plan["digest"], reservation, "0.10", "never-reveal", transport=self.no_send)
        self.assertEqual(self.cli("list"), [])
        self.assertFalse((self.folder / "results").exists())
        with database(self.home) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM experiment_charges").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM experiment_jobs").fetchone()[0], 0)
        self.assert_private()

    def test_missing_lock_does_not_allow_replacement_of_a_waiting_controller(self):
        with self.armed(self.no_send) as (offer, args, future, _):
            lock = self.home / f"experiment-{offer}.lock"
            hidden = lock.rename(self.root / "hidden")
            try:
                with self.assertRaisesRegex(ValueError, "Cannot verify"):
                    serve(self.home, self.path, args[3], uuid4().hex, "0.10", "never-reveal", transport=self.no_send)
            finally:
                hidden.rename(lock)
            self.assertEqual(self.active(), offer)
            self.cli("disarm", offer, "--digest", args[3])
            self.assertEqual(future.result(timeout=3)["sent"], 0)
        self.assertEqual(self.cli("list"), [])

    def test_declined_or_expired_never_send_or_reuse_permission(self):
        for which in ("decline", "expire"):
            with self.subTest(which=which), self.armed(self.no_send, seconds=2) as (offer, args, fut, reservation):
                if which == "decline":
                    self.cli("disarm", offer, "--digest", "0"*64, error="Reservation")
                    self.assertEqual(self.cli("disarm", offer, "--digest", args[3]), {"closed": True})
                self.assertEqual(fut.result(timeout=4), {"status": "closed", "sent": 0})
                self.cli(*args, error="Reservation")
                with self.assertRaisesRegex(ValueError, "already used"):
                    serve(self.home, self.path, args[3], reservation, "0.10", "never-reveal", transport=self.no_send)
        self.assertEqual(self.cli("list"), [])
        self.assertFalse((self.folder / "results").exists())
        self.assert_private()

    def test_changed_limit_prompt_or_credential_cannot_arm(self):
        original = self.path.read_text()
        initial = self.cli("preview", self.path)
        for wrong in ("0.01", "0.11", "nan"):
            with self.assertRaisesRegex(ValueError, "limit"):
                serve(self.home, self.path, initial["digest"], uuid4().hex, wrong, "never-reveal", transport=self.no_send)
        with self.assertRaisesRegex(ValueError, "credential"):
            serve(self.home, self.path, initial["digest"], uuid4().hex, "0.10", None, transport=self.no_send)
        for a, b in (("8192", "8191"), ('"0.10"', '"0.09"'), ("Count repeated", "Count all repeated")):
            self.path.write_text(original.replace(a, b))
            with self.assertRaisesRegex(ValueError, "Inputs changed"):
                serve(self.home, self.path, initial["digest"], uuid4().hex, "0.10", "never-reveal", transport=self.no_send)
            updated = self.cli("preview", self.path)
            with self.assertRaisesRegex(ValueError, "reviewed June"):
                serve(self.home, self.path, updated["digest"], uuid4().hex, "0.10", "never-reveal", transport=self.no_send)
        self.assertFalse(self.home.exists())

    def test_decline_stale_file_and_crossed_confirmation_without_sending(self):
        with self.armed(self.no_send) as (offer, args, fut, reservation):
            with self.assertRaisesRegex(ValueError, "active controller"):
                serve(self.home, self.path, args[3], uuid4().hex, "0.10", "never-reveal", transport=self.no_send)
            self.cli(*args, "--queue-only", error="OpenAI")
            self.cli(*args, "--approve-live", uuid4().hex, error="OpenAI")
            self.path.write_text(self.path.read_text() + "\n")
            self.assertFalse(self.cli("preview", self.path)["availability"]["ready"])
            self.cli(*args, error="Inputs changed")
            self.cli("disarm", offer, "--digest", args[3])
            self.assertEqual(fut.result()["sent"], 0)
        self.assertEqual(self.cli("list"), [])

    def test_simultaneous_approvals_create_only_one_run(self):
        from experiment_cli import command
        from experiment_offers import PAIR
        sent = []

        def intercept(body, key):
            sent.append(digest(body))
            return response(len(sent))

        with self.armed(intercept) as (offer, args, future, _):
            def confirm(key):
                try:
                    return command([str(a) if a != args[5] else key for a in args], self.home)["created"]
                except ValueError as exc:
                    self.assertIn("Reservation", str(exc))
                    return False
            with ThreadPoolExecutor(max_workers=2) as pair:
                self.assertEqual(sorted(pair.map(confirm, [uuid4().hex, uuid4().hex])), [False, True])
            future.result()
        self.assertEqual(sent, PAIR)
        self.assertEqual([r["id"] for r in self.cli("list")], [offer])

    def test_no_second_send_after_cancellation_or_changed_input(self):
        for which in ("edit", "cancel"):
            sent = []

            def intercept(body, key):
                sent.append(digest(body))
                if which == "edit":
                    self.path.write_text(self.path.read_text() + "\n")
                else:
                    self.cli("cancel", offer)
                return response(1)

            with self.subTest(which=which), self.armed(intercept) as (offer, args, fut, reservation):
                self.cli(*args)
                fut.result()
                if which == "edit":
                    self.cli(*args, error="Inputs changed")
                else:
                    self.assertFalse(self.cli(*args)["created"])
            report = self.cli("show", offer)
            self.assertEqual(report["status"], "incomplete" if which == "edit" else "canceled")
            self.assertEqual((report["graded"], len(sent), len(report["charges"])), (1, 1, 1))
            self.assertEqual(report["jobs"][1]["attempt"], 0)
            self.assertEqual(report["charges"][0]["request"], sent[0])
            self.assertEqual(report["reserved_nano_usd"], 0)
            self.cli("work", offer)
            self.assertEqual(self.cli("show", offer), report)
            with self.assertRaisesRegex(ValueError, "already used"):
                serve(self.home, self.path, self.cli("preview", self.path)["digest"], reservation,
                      "0.10", "never-reveal", transport=intercept)
            self.assertEqual(len(sent), 1)
        self.assert_private()

    def test_lost_second_reply_retains_full_reservation_and_one_distinct_response(self):
        from experiment_hosted import account
        from experiment_offers import PAIR, PER_REQUEST_NANO
        import sqlite3

        sent = []

        def intercept(body, key):
            sent.append(digest(body))
            if len(sent) == 2:
                raise TimeoutError("never-reveal")
            return response(1)

        with self.armed(intercept) as (offer, args, future, _):
            self.cli(*args)
            summary = future.result()
            self.assertEqual(summary["unresolved_attempts"], 1)
        report = self.cli("show", offer)
        self.assertEqual(sent, PAIR)
        self.assertEqual(report["graded"], 1)
        self.assertEqual(report["model_calls"], 0)
        self.assertEqual(report["confirmed_replies"], 1)
        self.assertEqual(report["reserved_attempts"], 2)
        self.assertEqual(report["unresolved_attempts"], 1)
        # Check monetary arithmetic only, in an ephemeral in-memory ledger with no provider route.
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE experiment_charges(run,slot,request,amount,at)")
        for slot, request in enumerate(PAIR):
            db.execute("INSERT INTO experiment_charges VALUES (?,?,?,?,?)",
                       (offer, slot, request, PER_REQUEST_NANO, "fixture"))
        report["manifest"]["hosted"]["mode"] = "live"
        account(db, report)
        self.assertEqual(report["reserved_nano_usd"], 100_000_000)
        self.assertEqual(report["model_calls"], 1)
        self.assertEqual(report["unresolved_attempts"], 1)

    def test_reservation_revalidates_inputs_output_and_expiry_after_a_waiting_writer(self):
        from threading import Event
        from experiment_provider import reserve
        for issue in ("yaml", "output", "expires"):
            locked, waiting = Event(), Event()

            def edit():
                with database(self.home, create=True) as other, other:
                    other.execute("BEGIN IMMEDIATE")
                    locked.set()
                    self.assertTrue(waiting.wait(timeout=4))
                    self.assertFalse(other.execute("SELECT 1 FROM experiment_charges WHERE run=?", (offer,)).fetchall())
                    if issue == "yaml":
                        self.path.write_bytes(self.path.read_bytes() + b"\n")
                    elif issue == "output":
                        folder = self.folder / "results" / offer
                        folder.mkdir(exist_ok=True, parents=True)
                        (folder / "job-1-attempt-1.json").write_bytes(b"changed")
                    else:
                        other.execute("UPDATE experiment_offers SET expires=0 WHERE id=?", (offer,))

            def blocked(db, *params):
                task = pool.submit(edit)
                self.assertTrue(locked.wait(timeout=3))
                db.set_trace_callback(lambda sql: waiting.set() if "BEGIN IMMEDIATE" in sql else None)
                try:
                    return reserve(db, *params)
                finally:
                    db.set_trace_callback(None)
                    task.result(timeout=5)

            with self.subTest(issue=issue), ThreadPoolExecutor(max_workers=1) as pool, \
                    patch("experiment_provider.reserve", blocked), self.armed(self.no_send) as (offer, args, fut, _):
                self.cli(*args)
                fut.result()
                run = self.cli("show", offer)
                self.assertTrue(waiting.is_set())
                self.assertEqual((len(run["charges"]), run["graded"], run["status"]), (0, 0, "incomplete"))
                self.assertEqual(self.unexpected, [])

    def test_changes_after_reserving_prevent_transmission_without_reusing_the_slot(self):
        from experiment_provider import reserve
        for issue in ("yaml", "expires", "cancel"):
            def changed(db, *args):
                job = reserve(db, *args)
                if issue == "yaml":
                    self.path.write_bytes(self.path.read_bytes() + b" ")
                elif issue == "expires":
                    with db:
                        db.execute("UPDATE experiment_offers SET expires=0 WHERE id=?", (offer,))
                else:
                    self.cli("cancel", offer)
                return job

            with self.subTest(issue=issue), patch("experiment_provider.reserve", changed), \
                    self.armed(self.no_send) as (offer, args, fut, _):
                self.cli(*args)
                fut.result()
                self.cli("work", offer)
                run = self.cli("show", offer)
                self.assertEqual((len(run["charges"]), run["graded"], self.unexpected), (1, 0, []))
                self.assertEqual(run["jobs"][0]["error"], "Stopped before sending")
                self.assertEqual(run["jobs"][1]["attempt"], 0)

    def test_expiry_between_sends_closes_the_pair(self):
        sent = []

        def intercept(body, key):
            sent.append(digest(body))
            with database(self.home) as db:
                until = db.execute("SELECT expires FROM experiment_offers WHERE id=?", (offer,)).fetchone()[0]
            time.sleep(max(.01, until - time.time() + .05))
            return response(len(sent))

        with self.armed(intercept, seconds=2) as (offer, args, future, _):
            self.cli(*args)
            result = future.result()
            self.assertEqual((len(sent), result["graded"], result["status"]), (1, 1, "incomplete"))
            self.assertEqual(self.cli("show", offer)["jobs"][1]["attempt"], 0)

    def test_stale_or_unrelated_output_stops_before_the_next_reservation(self):
        from experiment_provider import accept
        from experiment_offers import PAIR
        for when, calls in (("before", 0), ("between", 1)):
            sent = []

            def intercept(body, key):
                sent.append(digest(body))
                return response(len(sent))

            def changed(*args):
                accept(*args)
                (folder / "job-1-attempt-1.json").write_bytes(b"changed")

            with self.subTest(when=when), patch("experiment_provider.accept", changed):
                try:
                    with self.armed(intercept) as (offer, args, fut, reservation):
                        folder = self.folder / "results" / offer
                        if when == "before":
                            folder.mkdir(parents=True)
                            (folder / "job-2-attempt-1.json").write_bytes(b"untracked")
                        self.cli(*args)
                        fut.result()
                except ValueError as exc:
                    self.assertIn("saved outputs", str(exc))
                self.assertEqual(sent, PAIR[:calls])
                report = self.cli("show", offer)
                self.assertEqual(report["graded"], 0)
                self.assertIn(report["status"], ("damaged", "incomplete"))
                self.assertEqual(len(report["charges"]), calls)

    def test_hard_stops_only_settle_saved_work_on_keyless_reopen(self):
        from experiment_offers import PAIR
        for stop, calls, checked in (("claimed", 0, 0), ("loss", 1, 0), ("committed", 1, 1), ("written", 1, 1),
                                     ("saved", 1, 1), ("receipt", 2, 2)):
            with self.subTest(stop=stop):
                log = self.root / (stop + ".log")
                preview = self.cli("preview", self.path)
                code = ("import sys;sys.path.insert(0,sys.argv[1]);"
                        "from test_experiment_provider import crash_fixture;crash_fixture(*sys.argv[2:])")
                with subprocess.Popen([sys.executable, "-IB", "-c", code, str(Path(__file__).parent),
                                       self.path, preview["digest"], stop, log], env=self.env,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
                    offer = self.active(proc)
                    args = self.grant(offer, preview)
                    self.cli(*args)
                    out, err = proc.communicate(timeout=8)
                    self.assertEqual((proc.returncode, out, err), (71, b"", b""))
                self.assertFalse(controller_present(self.home, offer))
                before = self.cli("show", offer)
                self.assertEqual(before["graded"], 0)
                self.assertEqual(before["status"], "publishing" if stop == "receipt" else "interrupted")
                if stop == "loss":
                    self.assertEqual(before["jobs"][0]["state"], "unknown")
                self.assertFalse(self.cli(*args)["created"])
                receipt = self.folder / "results" / offer / "receipt.json"
                saved = receipt.read_bytes() if receipt.exists() else None
                self.cli("work", offer)
                result = self.cli("show", offer)
                self.assertEqual(result["status"], "complete" if checked == 2 else "incomplete")
                self.assertEqual((result["graded"], len(result["charges"])), (checked, calls))
                if saved:
                    self.assertEqual(receipt.read_bytes(), saved)
                if stop == "claimed":
                    self.assertEqual([job["error"] for job in result["jobs"]], ["Not sent", "Not sent"])
                if stop == "loss":
                    self.assertEqual(result["jobs"][0]["error"], "Call unconfirmed. No retry.")
                    self.cli("preview-regrade", offer, error="Restore")
                self.cli("resume", offer)
                self.assertEqual(self.cli("show", offer), result)
                self.assertEqual(log.read_text().splitlines() if log.exists() else [], PAIR[:calls])
                with database(self.home) as db:
                    self.assertFalse(db.execute("SELECT 1 FROM experiment_replies").fetchall())
        self.assert_private()


def crash_fixture(path, reviewed, stop, logfile):
    """Used only in a disposable child process. Stop before any finally block can repair the state."""
    from experiment_executor import save
    from sidework import home_path

    def intercept(body, key):
        with Path(logfile).open("a") as stream:
            print(digest(body), file=stream)
        if stop == "loss":
            os._exit(71)
        return response(len(Path(logfile).read_text().splitlines()))

    def publish(*args):
        save(*args)
        os._exit(71)

    def after_save(*args):
        os._exit(71)

    target = {"claimed": {"experiment_provider.dispatch": after_save}, "loss": {}, "committed": {"experiment_hosted.save": after_save},
              "written": {"experiment_hosted.save": publish}, "saved": {"experiment_hosted.verify_saved": after_save},
              "receipt": {"experiment_executor.save": publish}}[stop]
    for name, action in target.items():
        patch(name, action).start()
    serve(home_path(), path, reviewed, uuid4().hex, "0.10", "never-reveal", transport=intercept, wait_seconds=6)

class ReplyBoundary(ControllerFixture):
    def setUp(self):
        super().setUp()
        plan = self.cli("preview", self.path)
        self.body = encoded(self.cli("requests", self.path, "--digest", plan["digest"])[0]["json"])

    def test_fixed_transport_never_follows_or_retries(self):
        from experiment_openai import MAX_REPLY, TIMEOUT, NotSent, post, receive

        def fake_http(body, key):
            return post(body, key, lambda: None)
        with patch("experiment_openai.http.client.HTTPSConnection") as constructor:
            conn = constructor.return_value
            reply = conn.getresponse.return_value
            reply.status = 307
            result = receive(fake_http, self.body, "never-reveal")
            self.assertEqual(result["status"], "uncertain")
            constructor.assert_called_once()
            self.assertEqual(constructor.call_args.args, ("api.openai.com",))
            self.assertEqual(constructor.call_args.kwargs["timeout"], TIMEOUT)
            conn.request.assert_called_once_with("POST", "/v1/responses", self.body, headers={
                "Authorization": "Bearer never-reveal", "Content-Type": "application/json"})
            conn.close.assert_called_once()
            reply.read.assert_not_called()
            reply.status = 200
            reply.read.return_value = b"x" * (MAX_REPLY + 1)
            self.assertEqual(receive(fake_http, self.body, "never-reveal")["status"], "uncertain")
            reply.read.assert_called_once_with(MAX_REPLY + 1)
            conn.getresponse.side_effect = TimeoutError("never-reveal")
            self.assertEqual(receive(fake_http, self.body, "never-reveal")["status"], "uncertain")
            self.assertEqual(conn.request.call_count, 3)
            self.assertEqual(conn.close.call_count, 3)

            def expired():
                raise NotSent()

            stopped = receive(lambda data, key: post(data, key, expired), self.body, "never-reveal")
            self.assertEqual(stopped["status"], "unsent")
            self.assertEqual(conn.request.call_count, 3)
            self.assertEqual(conn.close.call_count, 4)

    def test_unusable_accounting_or_identity_stops_the_pair_after_one_attempt(self):
        for field, value in (
                ("store", True), ("store", 0), ("store", None), ("id", "  "), ("id", 1),
                ("total_tokens", 1), ("total_tokens", 935.0), ("input_tokens", 0), ("output_tokens", False),
                ("input_tokens_details", {"cached_tokens": 701}), ("input_tokens_details", {"cached_tokens": -1}),
                ("output_tokens_details", "bad"), ("output_tokens_details", {"reasoning_tokens": 236}),
                ("output_tokens_details", {"reasoning_tokens": True})):
            calls = []

            def intercept(body, key):
                calls.append(digest(body))
                data = json.loads(response(len(calls))[1])
                target = data if field in ("store", "id") else data["usage"]
                if value is None:
                    del target[field]
                else:
                    target[field] = value
                return 200, encoded(data)

            with self.subTest(field=field, value=value), self.armed(intercept) as (offer, args, future, _):
                self.cli(*args)
                result = future.result()
                self.assertEqual((len(calls), result["graded"], result["status"]), (1, 0, "incomplete"))
                report = self.cli("show", offer)
                self.assertEqual(report["unresolved_attempts"], 1)
                self.assertEqual(report["reserved_attempts"], 1)
                self.assertEqual(report["jobs"][0]["record"]["status"], "uncertain")
                self.assertEqual(report["jobs"][1]["attempt"], 0)

    def test_nested_counts_can_be_unknown_but_cannot_be_invented(self):
        from experiment_openai import receive
        data = json.loads(response(1)[1])
        del data["usage"]["output_tokens_details"]
        del data["usage"]["input_tokens_details"]
        result = receive(lambda *_: (200, encoded(data)), self.body, "never-reveal")
        self.assertEqual(result["status"], "answered")
        self.assertIsNone(result["usage"]["reasoning_tokens"])
        self.assertIsNone(result["usage"]["cached_tokens"])

    def test_ambiguous_mode_cannot_be_offered_or_confirmed(self):
        with self.armed(self.no_send) as (offer, args, future, _):
            with database(self.home, create=True) as db, db:
                db.execute("UPDATE experiment_offers SET mode='unrecognized' WHERE id=?", (offer,))
            self.assertFalse(self.cli("preview", self.path)["availability"]["ready"])
            self.cli(*args, error="Reservation")
            self.cli("disarm", offer, "--digest", args[3])
            self.assertEqual(future.result()["sent"], 0)

    def test_wrong_profile_missing_identity_redirect_refusal_and_shape(self):
        from experiment_openai import receive
        data = json.loads(response(1)[1])
        initial = data["output"][1]["content"][0]
        answer = json.loads(initial["text"])
        flat = {**answer["numbers"], "evidence": [{"row_id": c["row"], "column": "today", "value": c["value"]}
                                                for c in answer["evidence"]]}
        for change in ({"status": "incomplete"}, {"error": "never-reveal"}, {"reasoning": {}},
                       {"service_tier": "priority"}, {"model": "other"}, {"id": ""},
                       {"output": [*data["output"], {"type": "function_call"}]}):
            with self.subTest(change=change):
                item = receive(lambda *_: (200, encoded({**data, **change})), self.body, "never-reveal")
                self.assertEqual(item["status"], "uncertain")
                self.assertNotIn("never-reveal", json.dumps(item))
        for bad in (flat, {**answer, "explanation": "never-reveal"}, {**answer, "numbers": {}},
                    {**answer, "evidence": [{"row": "never-reveal", "column": "today", "value": 1}]},
                    {**answer, "numbers": {**answer["numbers"], "issued": True}}):
            initial["text"] = json.dumps(bad)
            item = receive(lambda *_: (200, encoded(data)), self.body, "never-reveal")
            self.assertEqual(item["status"], "invalid")
            self.assertNotIn("output", item)
            self.assertNotIn("never-reveal", json.dumps(item))
        initial["text"] = json.dumps(answer).replace('{"numbers":', '{"numbers":{},"numbers":')
        self.assertEqual(receive(lambda *_: (200, encoded(data)), self.body, "never-reveal")["status"], "invalid")
        initial.update(type="refusal", refusal="never-reveal")
        item = receive(lambda *_: (200, encoded(data)), self.body, "never-reveal")
        self.assertEqual(item["status"], "declined")
        self.assertNotIn("never-reveal", json.dumps(item))

    def test_lost_reply_invalid_shape_missing_usage_or_repeated_response_do_not_inflate_grades(self):
        for issue, calls, graded in (("loss", 1, 0), ("shape", 1, 0), ("refusal", 1, 0), ("missing", 1, 0),
                                     ("over", 1, 0), ("repeated", 2, 1), ("limit", 1, 0)):
            sent = []

            def intercept(body, key):
                sent.append(digest(body))
                if issue == "loss":
                    raise TimeoutError("never-reveal")
                if issue == "limit":
                    return 429, b"never-reveal"
                data = json.loads(response(1)[1])
                text = data["output"][1]["content"][0]
                if issue == "shape":
                    answer = json.loads(text["text"])
                    text["text"] = json.dumps({**answer["numbers"], "evidence": answer["evidence"]})
                if issue == "refusal":
                    text.update(type="refusal", refusal="never-reveal")
                if issue == "missing":
                    del data["usage"]
                if issue == "over":
                    data["usage"]["output_tokens"] = 8193
                return 200, encoded(data)

            with self.subTest(issue=issue), self.armed(intercept) as (offer, args, future, reservation):
                self.cli(*args)
                summary = future.result()
                self.assertEqual((summary["status"], summary["graded"], summary["total"]),
                                 ("incomplete", graded, 2))
                run = self.cli("show", offer)
                self.assertEqual((len(sent), len(run["charges"]), run["graded"]), (calls, calls, graded))
                confirmed = 0 if issue in ("limit", "loss", "missing", "over") else 1
                self.assertEqual(run["reserved_attempts"], calls)
                self.assertEqual(run["confirmed_replies"], confirmed)
                self.assertEqual(run["unresolved_attempts"], calls - confirmed)
                self.assertEqual(run["model_calls"], 0)
                self.assertEqual(run["status"], "incomplete")
                if issue == "shape":
                    self.assertEqual(run["jobs"][0]["record"]["status"], "invalid")
                    self.assertEqual(run["jobs"][0]["error"], "Invalid answer format")
                    self.assertNotIn("numbers_ok", run["jobs"][0])
                if issue in ("missing", "over"):
                    self.assertIsNone(run["jobs"][0]["record"]["usage"])
                if issue == "repeated":
                    self.assertEqual(run["jobs"][1]["error"], "Response ID repeated")
                if issue == "limit":
                    self.assertEqual(run["jobs"][0]["error"], "Rate or quota limit")
                self.cli("work", offer)
                self.assertEqual(self.cli("show", offer), run)
                self.assertEqual(len(sent), calls)
                self.assert_private()


def offline():
    """CLI fixture for rehearsing the foreground confirmation. Never loads a key."""
    from sidework import home_path
    parser = argparse.ArgumentParser(description=offline.__doc__)
    parser.add_argument("path")
    parser.add_argument("--digest", required=True)
    parser.add_argument("--wait-seconds", type=int, default=120)
    args = parser.parse_args()
    sent = []

    def intercept(body, _):
        sent.append(digest(body))
        return response(len(sent))

    result = serve(home_path(), args.path, args.digest, uuid4().hex, "0.10", "synthetic",
                   transport=intercept, wait_seconds=args.wait_seconds)
    print(json.dumps({**result, "intercepted": sent, "model_calls": 0}))


if __name__ == "__main__":
    try:
        offline()
    except (ValueError, OSError, KeyboardInterrupt):
        sys.exit("Simulation stopped. Check the active offer, preview and saved runs.")
