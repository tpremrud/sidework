"""Durable hosted job accounting and keyless recovery. This module cannot send a request."""
import json

from experiment_executor import finish, score
from experiment_judge import display_answer, judge
from experiment_offers import PAIR, PER_REQUEST_NANO
from experiment_plan import require
from experiment_records import payload, validate_output
from experiment_store import checked_bytes, event, get_run, jobs, move, output_name, save
from experiment_exchange import answer_schema
from store import now
from worker import digest, encoded

UNCERTAIN = "Call unconfirmed. No retry."


def reserve(db, run, slot, mode):
    """One nonreusable reservation per request, committed before handing any bytes to the transport."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        offer = db.execute("SELECT * FROM experiment_offers WHERE id=?", (run,)).fetchone()
        row = get_run(db, run)
        require(offer and offer["mode"] == mode and offer["phase"] == "confirmed"
                and row["status"] == "running" and not row["canceled"], "No active reservation")
        used = db.execute("SELECT COUNT(*) FROM experiment_charges WHERE run=?", (run,)).fetchone()[0]
        require(0 <= slot < 2 and slot == used, "Reservation used or out of order")
        job = jobs(db, run)[slot]
        require(job["state"] == "queued" and not job["attempt"], "Attempt already used")
        db.execute("INSERT INTO experiment_charges(run,slot,request,amount,at) VALUES(?,?,?,?,?)",
                   (run, slot, PAIR[slot], 0 if mode == "intercepted" else PER_REQUEST_NANO, now()))
        db.execute("UPDATE experiment_jobs SET state='running',attempt=1 WHERE run=? AND slot=?", (run, slot))
        db.execute("UPDATE experiments SET peak=1 WHERE id=?", (run,))
        job.update(state="running", attempt=1)
        event(db, run, "reserved", job)
        event(db, run, "running", job)
    return job


def response_record(manifest, job, started, result):
    slot = job["slot"]
    item = {"id": f"job-{slot + 1}", "case_id": manifest["case_ids"][job["case_index"]],
            "variant": job["variant"], "attempt": job["attempt"], "input_sha256": PAIR[slot]}
    task = {"run": job["run"], "task": manifest["spec"]["task"]}
    row = {**result, "started_at": started, "finished_at": now()}
    record = payload(task, item, "openai-responses" if manifest["hosted"]["mode"] == "live" else "intercepted", row)
    record["record"]["provider"] = {k: v for k, v in result.items() if k not in ("output", "usage", "status")}
    return record


def check_record(manifest, job, output):
    data = output["record"]
    answer = output["answer"]
    require(data["run"] == job["run"] and data["task"] == manifest["spec"]["task"]
            and data["case_id"] == manifest["case_ids"][job["case_index"]] == output["case_id"]
            and data["variant"] == job["variant"] == output["variant"] and data["attempt"] == job["attempt"] == 1
            and data["id"] == f"job-{job['slot'] + 1}"
            and data["input_sha256"] == manifest["hosted"]["requests"][job["slot"]]
            and data["output_sha256"] == (digest(encoded(answer)) if answer is not None else None),
            "Wrong hosted assignment")
    if data["status"] == "answered":
        validate_output(answer, answer_schema(manifest))
    else:
        require(answer is None and data["status"] in ("invalid", "uncertain", "declined"), "Wrong hosted status")
    return data


def inspect_output(manifest, job, case, output):
    record = check_record(manifest, job, output)
    job["record"] = record
    if job["state"] == "complete":
        require(record["status"] == "answered", "Unconfirmed grade")
        rule = manifest["spec"]["grader"]
        expected = judge(rule, case, output["answer"])
        require(encoded(expected) == encoded(json.loads(job.pop("grade"))), "Saved grade changed")
        job.update(answer=display_answer(rule, output["answer"]), **expected)
    elif job["state"] == "failed":
        require(job["grade"] is None, "Unexpected grade")


def account(db, report):
    """Recorded attempts count against the ceiling even if no response came back."""
    live = report["manifest"]["hosted"]["mode"] == "live"
    charges = [dict(row) for row in db.execute(
        "SELECT slot,request,amount,at FROM experiment_charges WHERE run=? ORDER BY slot", (report["id"],))]
    started = [j for j in report["jobs"] if j["attempt"]]
    require(len(charges) == len(started) <= 2, "Request ledger changed")
    for slot, (entry, job) in enumerate(zip(charges, started)):
        require(entry["slot"] == job["slot"] == slot and entry["amount"] == (PER_REQUEST_NANO if live else 0)
                and entry["request"] == report["manifest"]["hosted"]["requests"][slot], "Charge binding changed")
    report.update(backend="openai-responses" if live else "intercepted", charges=charges,
                  reserved_nano_usd=sum(c["amount"] for c in charges),
                  model_calls=sum(j.get("record", {}).get("provider", {}).get("completion") == "completed"
                                  for j in started) if live else 0)


def verify_saved(db, manifest, cases, job, raw):
    output = json.loads(raw)
    record = check_record(manifest, job, output)
    if record["status"] != "answered":
        move(db, job, "failed", error=record["provider"]["reason"])
        return
    if job["state"] != "verifying":
        move(db, job, "verifying")
    grade = score(manifest, cases[job["case_index"]], output["answer"])
    move(db, job, "complete", grade=grade)


def accept(db, manifest, cases, job, started, result):
    output = response_record(manifest, job, started, result)
    check_record(manifest, job, output)
    raw = encoded(output)
    # Only the schema-checked result enters the journal. A crash during file publication
    # may repeat a local write of these exact bytes, never the provider request.
    with db:
        db.execute("INSERT INTO experiment_replies VALUES(?,?,?,?)",
                   (job["run"], job["slot"], digest(raw), raw))
        event(db, job["run"], "received", job)
    publish_answer(db, manifest, cases, job)


def publish_answer(db, manifest, cases, job):
    identity = (job["run"], job["slot"])
    pending = db.execute("SELECT * FROM experiment_replies WHERE run=? AND slot=?", identity).fetchone()
    if pending:
        checksum, raw = pending["checksum"], pending["payload"]
        require(digest(raw) == checksum and job["state"] in ("running", "saved"), "Pending answer changed")
        check_record(manifest, job, json.loads(raw))
        if job["state"] == "running":
            save(manifest, job["run"], output_name(job), raw)
            move(db, job, "saved", output_hash=checksum)
        else:
            require(checksum == job["output_hash"], "Saved answer changed")
        with db:
            db.execute("DELETE FROM experiment_replies WHERE run=? AND slot=?", identity)
    elif job["state"] == "running":
        move(db, job, "failed", error=UNCERTAIN)
        return
    else:
        checksum = job["output_hash"]
    persisted = checked_bytes(manifest, job["run"], output_name(job), checksum)
    verify_saved(db, manifest, cases, job, persisted)


def settle(db, run, manifest, cases):
    """After any interruption, only account for attempted calls and check already saved answers."""
    canceled = get_run(db, run)["canceled"]
    for job in jobs(db, run):
        if job["state"] in ("complete", "failed", "canceled"):
            continue
        if job["attempt"]:
            publish_answer(db, manifest, cases, job)
        elif canceled:
            move(db, job, "canceled")
        else:
            move(db, job, "failed", error="Not sent")
    finish(db, run, manifest)
