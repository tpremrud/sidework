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
from experiment_hosted import accept, reserve, settle
from experiment_offers import KEY_REF, LIMIT_USD, arm, authorized_plan, reviewed_packets
from experiment_openai import post, receive
from experiment_plan import plan, require
from experiment_store import checked_bytes, database, event, frozen, get_run, output_name, result_dir
from store import now
from worker import encoded


def waiting(db, run, seconds):
    deadline = time.monotonic() + seconds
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


def dispatch(home, db, run, original, cases, bodies, mode, key, transport):
    manifest = authorized_plan(home, original, cases, run)
    row = get_run(db, run)
    snapshot, stored, entries = frozen(db, row)
    require(snapshot["digest"] == manifest["digest"] and encoded(stored) == encoded(cases)
            and all(j["state"] == "queued" and not j["attempt"] for j in entries), "Reservation mismatch")
    with db:
        db.execute("UPDATE experiments SET status='running',started_at=? WHERE id=?", (now(), run))
        event(db, run, "started")
    seen = set()
    try:
        for slot, body in enumerate(bodies):
            # Re-read the registered files at the last safe point, before reserving each request.
            current, _ = plan(original["reads"][0])
            if current["digest"] != original["digest"]:
                raise ValueError("Inputs changed")
            snapshot, _, entries = frozen(db, get_run(db, run))
            require(snapshot["digest"] == manifest["digest"], "Assignment changed")
            previous = entries[:slot]
            with result_dir(manifest, run, create=True) as folder:
                require(set(os.listdir(folder)) == {output_name(j) for j in previous},
                        "Unexpected saved answer")
            for saved in previous:
                require(saved["state"] == "complete", "Unconfirmed previous answer")
                checked_bytes(manifest, run, output_name(saved), saved["output_hash"])
            job = reserve(db, run, slot, mode)
            started = now()
            result = receive(transport, body, key)
            if result.get("id_sha256") in seen:
                result.pop("output", None)
                result.update(status="uncertain", reason="Response ID repeated")
            accept(db, manifest, cases, job, started, result)
            if result["status"] != "answered" or result.get("usage") is None:
                break
            seen.add(result["id_sha256"])
    except (ValueError, OSError):
        with db:
            event(db, run, "stopped", detail="Check inputs, storage and reservation")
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
        arm(db, run, reservation, original, mode, time.time() + wait_seconds)
        try:
            if not waiting(db, run, wait_seconds):
                return {"status": "closed", "sent": 0}
            dispatch(home, db, run, original, cases, bodies, mode, key, post if transport is None else transport)
            return {"status": get_run(db, run)["status"], "id": run}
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
