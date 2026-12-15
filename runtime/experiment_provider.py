"""Foreground only. One explicitly approved Responses pair. Never installed as a service."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from experiment_executor import controller
from experiment_hosted import accept, settle
from experiment_offers import KEY_REF, LIMIT_USD, PAIR, arm, authorized_plan, reviewed_packets, route
from experiment_openai import NotSent, post, receive
from experiment_plan import plan, require
from experiment_store import checked_bytes, database, event, frozen, get_run, output_name, result_dir, snapshot
from store import now
from worker import digest, encoded


def waiting(db, run, deadline):
    while True:
        offer = db.execute("SELECT phase,expires FROM experiment_offers WHERE id=?", (run,)).fetchone()
        if offer["phase"] == "confirmed":
            return True
        if offer["phase"] != "armed":
            return False
        if time.monotonic() >= deadline or time.time() >= offer["expires"]:
            with db:
                expired = db.execute("UPDATE experiment_offers SET phase='expired' WHERE id=? AND phase='armed'",
                                     (run,))
            if expired.rowcount:
                return False
            continue
        time.sleep(.12)


def recheck(db, run, slot, mode, *, reserved):
    """Run after acquiring the writer lock and again after commitment, before sending."""
    row = get_run(db, run)
    manifest, _, entries = frozen(db, row)
    profile = manifest["hosted"]
    current, cases = plan(manifest["reads"][0])
    require(current["digest"] == profile["plan"] and profile["requests"] == PAIR, "Inputs changed")
    reviewed_packets(current, cases)
    if slot:
        require(snapshot(db, row)["status"] == "running", "Check the first saved answer")
    previous = entries[:slot]
    with result_dir(manifest, run, create=True) as folder:
        require(set(os.listdir(folder)) == {output_name(j) for j in previous}, "Unexpected saved answer")
    for saved in previous:
        require(saved["state"] == "complete", "Unconfirmed previous answer")
        checked_bytes(manifest, run, output_name(saved), saved["output_hash"])
    charges = db.execute("SELECT * FROM experiment_charges WHERE run=? ORDER BY slot", (run,)).fetchall()
    require(0 <= slot < len(PAIR) and len(charges) == slot + int(reserved)
            and all(c["slot"] == i and c["request"] == PAIR[i] and c["amount"] == route(mode).reservation
                    for i, c in enumerate(charges)), "Reservation used or out of order")
    job = entries[slot]
    require((job["state"], job["attempt"]) == (("running", 1) if reserved else ("queued", 0)),
            "Attempt already used")
    offer = db.execute("SELECT * FROM experiment_offers WHERE id=?", (run,)).fetchone()
    row = get_run(db, run)
    require(offer and offer["mode"] == profile["mode"] == mode and offer["phase"] == "confirmed"
            and offer["plan"] == profile["plan"] and profile["run"] == run
            and row["status"] == "running" and not row["canceled"], "No active reservation")
    require(time.time() < offer["expires"], "Reservation expired")
    return job


def reserve(db, run, slot, mode):
    """A reservation and its attempt commit together before the first possible transmission."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        job = recheck(db, run, slot, mode, reserved=False)
        db.execute("INSERT INTO experiment_charges(run,slot,request,amount,at) VALUES(?,?,?,?,?)",
                   (run, slot, PAIR[slot], route(mode).reservation, now()))
        db.execute("UPDATE experiment_jobs SET state='running',attempt=1 WHERE run=? AND slot=?", (run, slot))
        db.execute("UPDATE experiments SET peak=1 WHERE id=?", (run,))
        job.update(state="running", attempt=1)
        event(db, run, "reserved", job)
        event(db, run, "running", job)
    return job


def dispatch(home, db, run, original, cases, bodies, mode, key, transport, deadline):
    manifest = authorized_plan(home, original, cases, run)
    row = get_run(db, run)
    queued, stored, entries = frozen(db, row)
    require(queued["digest"] == manifest["digest"] and encoded(stored) == encoded(cases)
            and all(j["state"] == "queued" and not j["attempt"] for j in entries), "Reservation mismatch")
    with db:
        db.execute("UPDATE experiments SET status='running',started_at=? WHERE id=?", (now(), run))
        event(db, run, "started")
    seen = set()
    try:
        for slot, body in enumerate(bodies):
            require(time.monotonic() < deadline, "Reservation expired")
            require(digest(body) == PAIR[slot], "Reservation changed")
            with result_dir(manifest, run, create=True):
                pass
            job = reserve(db, run, slot, mode)
            started = now()

            def guard():
                try:
                    recheck(db, run, slot, mode, reserved=True)
                    require(time.monotonic() < deadline, "Reservation expired")
                except (OSError, ValueError):
                    raise NotSent() from None

            def outbound(data, secret):
                guard()
                if transport is None:
                    return post(data, secret, guard)
                return transport(data, secret)

            result = receive(outbound, body, key)
            if result.get("id_sha256") in seen:
                result.pop("output", None)
                result.update(status="uncertain", reason="Response ID repeated")
            accept(db, manifest, cases, job, started, result)
            if result["status"] != "answered" or result.get("usage") is None:
                break
            seen.add(result["id_sha256"])
    except (ValueError, OSError) as error:
        reason = "Reservation expired" if error.args == ("Reservation expired",) else "Check inputs, storage and reservation"
        with db:
            event(db, run, "stopped", detail=reason)
    finally:
        settle(db, run, manifest, cases)


def serve(home, path, reviewed, reservation, limit_usd, key, *, transport=None, wait_seconds=120):
    """Only a caller injecting an in-memory transport can produce an intercepted record."""
    require(limit_usd == LIMIT_USD, "Use the exact independent run limit")
    require(type(wait_seconds) is int and 1 <= wait_seconds <= 300, "Use a wait of 1 to 300 seconds")
    require(type(key) is str and re.fullmatch(r"[A-Za-z0-9_.-]{8,512}", key), "Missing controller credential")
    original, cases = plan(path)
    require(original["digest"] == reviewed, "Inputs changed. Review the proposed requests.")
    bodies = [encoded(p["json"]) for p in reviewed_packets(original, cases)]
    mode = "live" if transport is None else "intercepted"
    run = uuid4().hex
    with database(home, create=True) as db, controller(home, run):
        deadline = time.monotonic() + wait_seconds
        arm(db, home, run, reservation, original, mode, time.time() + wait_seconds)
        try:
            if not waiting(db, run, deadline):
                return {"status": "closed", "sent": 0}
            dispatch(home, db, run, original, cases, bodies, mode, key, transport, deadline)
            report = snapshot(db, get_run(db, run))
            return {k: report[k] for k in ("id", "status", "graded", "total", "passed", "model_calls",
                                           "reserved_attempts", "confirmed_replies", "unresolved_attempts",
                                           "unsent_attempts", "reserved_nano_usd")}
        finally:
            with db:
                db.execute("UPDATE experiment_offers SET phase='closed' WHERE id=? AND phase IN ('armed','confirmed')",
                           (run,))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("path")
    parser.add_argument("--digest", required=True)
    parser.add_argument("--reservation", required=True, help="New 32-character reservation ID, never an API key")
    parser.add_argument("--limit-usd", required=True, choices=[LIMIT_USD])
    parser.add_argument("--key-ref", required=True, choices=[KEY_REF])
    parser.add_argument("--wait-seconds", type=int, default=120)
    args = parser.parse_args()
    # Only this explicitly launched foreground process ever takes the environment credential.
    key = os.environ.pop(KEY_REF, None)
    from sidework import home_path
    try:
        return serve(home_path(), args.path, args.digest, args.reservation, args.limit_usd, key,
                     wait_seconds=args.wait_seconds)
    finally:
        del key


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except (Exception, KeyboardInterrupt):
        print(json.dumps({"error": "Controller stopped. Check the saved run before any new approval."}),
              file=sys.stderr)
        sys.exit(1)
