"""Durable hosted job accounting and keyless recovery. This module cannot send a request."""
import json

from experiment_executor import finish, score
from experiment_offers import PAIR, route
from experiment_plan import require
from experiment_records import payload, validate_output
from experiment_store import checked_bytes, event, get_run, jobs, move, output_name, save
from experiment_exchange import answer_schema
from store import now
from worker import digest, encoded

UNCERTAIN = "Call unconfirmed. No retry."


def response_record(manifest, job, started, result):
    slot = job["slot"]
    item = {"id": f"job-{slot + 1}", "case_id": manifest["case_ids"][job["case_index"]],
            "variant": job["variant"], "attempt": job["attempt"], "input_sha256": PAIR[slot]}
    task = {"run": job["run"], "task": manifest["spec"]["task"]}
    row = {**result, "started_at": started, "finished_at": now()}
    record = payload(task, item, route(manifest["hosted"]["mode"]).backend, row)
    record["record"]["provider"] = {k: v for k, v in result.items() if k not in ("output", "usage", "status")}
    return record


def check_record(manifest, job, output):
    data = output["record"]
    answer = output["answer"]
    require(data["run"] == job["run"] and data["task"] == manifest["spec"]["task"]
            and data["producer"] == route(manifest["hosted"]["mode"]).backend
            and data["case_id"] == manifest["case_ids"][job["case_index"]] == output["case_id"]
            and data["variant"] == job["variant"] == output["variant"] and data["attempt"] == job["attempt"] == 1
            and data["id"] == f"job-{job['slot'] + 1}"
            and data["input_sha256"] == manifest["hosted"]["requests"][job["slot"]]
            and data["output_sha256"] == (digest(encoded(answer)) if answer is not None else None),
            "Wrong hosted assignment")
    if data["status"] == "answered":
        validate_output(answer, answer_schema(manifest))
    else:
        require(answer is None and data["status"] in ("invalid", "uncertain", "declined", "unsent"), "Wrong hosted status")
    return data


def inspect_output(manifest, job, output):
    record = check_record(manifest, job, output)
    job["record"] = record
    if job["state"] == "complete":
        require(record["status"] == "answered", "Unconfirmed grade")
    elif job["state"] == "failed":
        require(job["grade"] is None, "Unexpected grade")


def account(db, report):
    """Recorded attempts count against the ceiling even if no response came back."""
    target = route(report["manifest"]["hosted"]["mode"])
    charges = [dict(row) for row in db.execute(
        "SELECT slot,request,amount,at FROM experiment_charges WHERE run=? ORDER BY slot", (report["id"],))]
    started = [j for j in report["jobs"] if j["attempt"]]
    require(len(charges) == len(started) <= 2, "Request ledger changed")
    for slot, (entry, job) in enumerate(zip(charges, started)):
        require(entry["slot"] == job["slot"] == slot and entry["amount"] == target.reservation
                and entry["request"] == report["manifest"]["hosted"]["requests"][slot], "Charge binding changed")
    confirmed = {p["id_sha256"] for job in started
                 if (record := job.get("record")) and record["status"] not in ("uncertain", "unsent")
                 and (p := record["provider"])["completion"] == "completed" and p.get("id_sha256")}
    withheld = sum(j.get("record", {}).get("status") == "unsent" for j in started)
    report.update(backend=target.backend, charges=charges, reserved_attempts=len(charges),
                  confirmed_replies=len(confirmed), unsent_attempts=withheld,
                  unresolved_attempts=len(charges) - len(confirmed) - withheld,
                  reserved_nano_usd=sum(c["amount"] for c in charges),
                  model_calls=len(confirmed) if target.calls else 0)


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
