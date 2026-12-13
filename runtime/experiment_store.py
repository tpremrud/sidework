"""Durable confirmation, attempts and verified receipts for the experiment queue."""
from contextlib import contextmanager
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from experiment_grader import evaluate
from experiment_plan import directory, read_at, require
from store import connect, now
from worker import digest, encoded


SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments(
    id TEXT PRIMARY KEY, confirmation TEXT UNIQUE NOT NULL, manifest TEXT NOT NULL,
    cases TEXT NOT NULL, status TEXT NOT NULL, submitted_at TEXT NOT NULL,
    started_at TEXT, finished_at TEXT, canceled INTEGER DEFAULT 0,
    peak INTEGER DEFAULT 0, receipt TEXT);
CREATE TABLE IF NOT EXISTS experiment_offers(
    id TEXT PRIMARY KEY, reservation TEXT UNIQUE NOT NULL, plan TEXT NOT NULL, mode TEXT NOT NULL,
    expires REAL NOT NULL, phase TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS experiment_charges(
    run TEXT NOT NULL, slot INTEGER NOT NULL, request TEXT NOT NULL, amount INTEGER NOT NULL,
    at TEXT NOT NULL, PRIMARY KEY(run,slot));
CREATE TABLE IF NOT EXISTS experiment_replies(
    run TEXT NOT NULL, slot INTEGER NOT NULL, checksum TEXT NOT NULL, payload BLOB NOT NULL,
    PRIMARY KEY(run,slot));
CREATE TABLE IF NOT EXISTS experiment_grades(
    run TEXT NOT NULL, rule TEXT NOT NULL, checksum TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(run, rule));
CREATE TABLE IF NOT EXISTS experiment_exports(
    id TEXT PRIMARY KEY, confirmation TEXT UNIQUE NOT NULL, plan TEXT NOT NULL, task TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS experiment_pending_returns(run TEXT PRIMARY KEY, payload BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS experiment_publications(run TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS experiment_jobs(
    run TEXT NOT NULL, slot INTEGER NOT NULL, case_index INTEGER NOT NULL,
    variant TEXT NOT NULL, state TEXT NOT NULL, attempt INTEGER DEFAULT 0,
    output_hash TEXT, grade TEXT, error TEXT, PRIMARY KEY(run, slot));
CREATE TABLE IF NOT EXISTS experiment_events(
    cursor INTEGER PRIMARY KEY, run TEXT NOT NULL, slot INTEGER, attempt INTEGER,
    at TEXT NOT NULL, state TEXT NOT NULL, detail TEXT);
CREATE INDEX IF NOT EXISTS experiment_history ON experiment_events(run, cursor);
"""


@contextmanager
def database(home, create=False):
    if create:
        db = connect(home)
        db.executescript(SCHEMA)
    else:
        file = home / "controller.sqlite"
        if not file.exists():
            yield None
            return
        db = sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='experiments'").fetchone():
            db.close()
            yield None
            return
    try:
        yield db
    finally:
        db.close()


def event(db, run, state, job=None, detail=None):
    db.execute("INSERT INTO experiment_events(run,slot,attempt,at,state,detail) VALUES(?,?,?,?,?,?)",
               (run, job["slot"] if job else None, job["attempt"] if job else None, now(), state, detail))


def get_run(db, run):
    row = db and db.execute("SELECT * FROM experiments WHERE id=?", (run,)).fetchone()
    require(row is not None, "Unknown experiment")
    return row


def submit(home, manifest, cases, key, *, approved_id=None, returned=None):
    require("inference" not in manifest, "OpenAI preview cannot be submitted")
    require(re.fullmatch("[0-9a-f]{32}", key), "Use a new confirmation key")
    with database(home, create=True) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT id,manifest FROM experiments WHERE confirmation=?", (key,)).fetchone()
        if previous:
            require(json.loads(previous["manifest"])["digest"] == manifest["digest"],
                    "This confirmation already belongs to another plan")
            require(not approved_id or previous["id"] == approved_id, "Reservation mismatch")
            return previous["id"], False
        live = manifest["spec"]["compute"]["backend"] == "archil-exec"
        require(live == (approved_id is not None), "Missing or mismatched reservation")
        run = approved_id or uuid4().hex
        if "hosted" in manifest:
            from experiment_offers import claim
            require(not live and "exchange" not in manifest, "Invalid provider selection")
            run = claim(db, home, manifest)
        if "exchange" in manifest:
            from experiment_exchange import recheck_return
            run = manifest["exchange"]["run"]
            require(not live and returned and digest(returned) == manifest["hashes"]["returned"],
                    "Check the returned file")
            require(not db.execute("SELECT 1 FROM experiments WHERE id=?", (run,)).fetchone(),
                    "This task already has a return. Open the saved run.")
            recheck_return(manifest, returned)
            checked_bytes(manifest, run, "task.json", manifest["hashes"]["assignment"])
            check_return_folder(manifest, run)
            db.execute("INSERT INTO experiment_pending_returns(run,payload) VALUES (?,?)", (run, returned))
        db.execute("""INSERT INTO experiments(id,confirmation,manifest,cases,status,submitted_at)
                      VALUES(?,?,?,?,'queued',?)""",
                   (run, key, json.dumps(manifest), json.dumps(cases), now()))
        event(db, run, "submitted")
        for index in range(len(cases)):
            for arm, variant in enumerate(manifest["spec"]["variants"]):
                slot = index * 2 + arm
                db.execute("""INSERT INTO experiment_jobs(run,slot,case_index,variant,state)
                              VALUES(?,?,?,?,'queued')""", (run, slot, index, variant["id"]))
                event(db, run, "queued", {"slot": slot, "attempt": 0})
        if "exchange" in manifest:
            # Own the exact accepted bytes and queue together before touching the destination.
            db.commit()
            publish_return(db, manifest, run)
        return run, True


def jobs(db, run):
    return [dict(r) for r in db.execute("SELECT * FROM experiment_jobs WHERE run=? ORDER BY slot", (run,))]


def move(db, job, state, *, error=None, output_hash=None, grade=None):
    """Only the active attempt can advance. Accepted jobs have no outgoing transition."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        if state == "starting" and get_run(db, job["run"])["canceled"]:
            state = "canceled"
        changed = db.execute("""UPDATE experiment_jobs SET state=?,error=?,output_hash=coalesce(?,output_hash),
                                grade=?,attempt=attempt+? WHERE run=? AND slot=? AND state=? AND attempt=?
                                AND state NOT IN ('complete','canceled')""",
                             (state, error, output_hash, json.dumps(grade) if grade else None,
                              int(state == "starting"), job["run"], job["slot"], job["state"], job["attempt"]))
        require(changed.rowcount == 1, "A newer attempt already owns this job")
        job.update(state=state, attempt=job["attempt"] + int(state == "starting"))
        event(db, job["run"], state, job, error)
        if state == "running":
            db.execute("""UPDATE experiments SET peak=max(peak,(SELECT count(*) FROM experiment_jobs
                          WHERE run=experiments.id AND state='running')) WHERE id=?""", (job["run"],))


def output_name(job):
    return f"job-{job['slot'] + 1}-attempt-{job['attempt']}.json"


@contextmanager
def result_dir(manifest, run, create=False):
    require(re.fullmatch("[a-f0-9]{32}", run), "Invalid run ID")
    path = Path(manifest["results"]) / run
    with directory(path.anchor, path.parts[1:], create) as fd:
        yield fd


def check_return_folder(manifest, run, *, accepted=False):
    """A queued return owns no job or grade files yet. Never adopt a foreign output."""
    with result_dir(manifest, run) as folder:
        for name in os.listdir(folder):
            # A committed import can already have its exact checked return, or a
            # temporary link left by a hard stop. Temporary links are never read.
            if accepted and (name == "received.json" or name.startswith(".pending-")):
                continue
            name = name.casefold()
            require(name not in ("received.json", "receipt.json") and
                    not name.startswith(("grade-", "job-", ".pending-")),
                    "Task folder has reserved files. Keep replies in a separate folder.")


def pending_return(db, manifest, run):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='experiment_pending_returns'").fetchone():
        return None  # Read-only history from before the return journal.
    row = db.execute("SELECT payload FROM experiment_pending_returns WHERE run=?", (run,)).fetchone()
    if row:
        require(isinstance(row["payload"], bytes) and digest(row["payload"]) == manifest["hashes"]["returned"],
                "Return journal changed")
        return row["payload"]


def publish_return(db, manifest, run):
    """Finish a committed import without rereading agent files or overwriting evidence."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        check_return_folder(manifest, run, accepted=True)
        raw = pending_return(db, manifest, run)
        if raw is not None:
            checked_bytes(manifest, run, "task.json", manifest["hashes"]["assignment"])
            save(manifest, run, "received.json", raw)
            db.execute("DELETE FROM experiment_pending_returns WHERE run=?", (run,))


def save(manifest, run, name, data):
    """Publish completely written bytes without replacing any earlier output."""
    with result_dir(manifest, run, True) as folder:
        tmp = ".pending-" + uuid4().hex
        fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(tmp, name, src_dir_fd=folder, dst_dir_fd=folder)
            except FileExistsError:
                require(read_at(folder, name, len(data)) == data, "Saved bytes differ")
        finally:
            os.unlink(tmp, dir_fd=folder)
    return digest(data)


def checked_bytes(manifest, run, name, checksum):
    with result_dir(manifest, run) as fd:
        raw = read_at(fd, name, 4 * 1024 * 1024)
    require(digest(raw) == checksum, "Saved bytes changed")
    return raw


def checked_read(manifest, run, name, checksum):
    return json.loads(checked_bytes(manifest, run, name, checksum))


def pending_publication(db, run):
    return db.execute("SELECT 1 FROM experiment_publications WHERE run=?", (run,)).fetchone() is not None


def frozen(db, row):
    try:
        manifest, cases = json.loads(row["manifest"]), json.loads(row["cases"])
        content = {k: v for k, v in manifest.items() if k != "digest"}
        require(digest(encoded(content)) == manifest["digest"] and
                digest(encoded(cases)) == manifest["hashes"]["cases"], "Experiment snapshot damaged")
        entries = jobs(db, row["id"])
        expected = [(i, arm["id"]) for i in range(len(cases)) for arm in manifest["spec"]["variants"]]
        require(len(entries) == manifest["jobs"] == len(expected) and
                [(job["slot"], job["case_index"], job["variant"]) for job in entries] ==
                [(slot, i, variant) for slot, (i, variant) in enumerate(expected)], "Experiment queue damaged")
        return manifest, cases, entries
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Experiment snapshot damaged") from None


def saved_answer(case, variant):
    if "returns" in case:
        return case["returns"][variant]
    return {"case_id": case["case_id"], "variant": variant, "answer": case["saved_answers"][variant]}


def check_publication(db, row, report):
    """Pending bytes must match the original commit even when the file already exists."""
    if report["status"] == "damaged":
        return
    run = row["id"]
    pending = pending_publication(db, run)
    if not pending and not row["receipt"] and row["status"] not in ("complete", "incomplete", "canceled"):
        return
    try:
        require(digest(encoded(report)) == row["receipt"], "Stored result changed")
        try:
            checked_bytes(report["manifest"], run, "receipt.json", row["receipt"])
        except FileNotFoundError:
            if not pending:
                raise
        if pending:
            report.update(status="publishing", finished_at=None)
    except (OSError, ValueError):
        report.update(status="damaged", error="Receipt missing or changed")


def snapshot(db, row, publishing=False):
    run = row["id"]
    manifest, cases, entries = frozen(db, row)
    report = {k: row[k] for k in ("id", "status", "submitted_at", "started_at", "finished_at", "peak")}
    spec = manifest["spec"]
    report["cancel_requested"] = bool(row["canceled"])
    report.update(name=spec["name"], backend=spec["compute"]["backend"], total=manifest["jobs"],
                  model_calls=0, manifest=manifest, jobs=entries, cases=cases, graded=0, passed=0)
    if row["started_at"]:
        start = datetime.fromisoformat(row["started_at"])
        end = datetime.fromisoformat(row["finished_at"] or now())
        report["elapsed_seconds"] = max(0, (end - start).total_seconds())
    intervals, outputs = [], {}
    live = report["backend"] == "archil-exec"
    original = [dict(job) for job in entries] if live else []
    hosted = "hosted" in manifest
    imported = "exchange" in manifest
    if imported:
        try:
            checked_bytes(manifest, run, "task.json", manifest["hashes"]["assignment"])
            pending = None
            if row["status"] == "queued":
                check_return_folder(manifest, run, accepted=True)
                pending = pending_return(db, manifest, run)
            try:
                checked_bytes(manifest, run, "received.json", manifest["hashes"]["returned"])
            except FileNotFoundError:
                # Only an unacknowledged, durably accepted return can recreate this file.
                require(pending is not None, "Missing return")
        except (ValueError, OSError):
            report.update(status="damaged", error="Assignment or return changed")
    for job in entries:
        if job["state"] != "complete" and not ((live or imported or hosted) and job["output_hash"]):
            continue
        try:
            raw = checked_bytes(manifest, run, output_name(job), job["output_hash"])
            payload = json.loads(raw)
            if hosted:
                from experiment_hosted import inspect_output
                inspect_output(manifest, job, payload)
                if job["state"] != "complete":
                    continue
            if live:
                outputs[str(job["slot"])] = raw
                job.update({k: payload[k] for k in ("worker", "start_ns", "end_ns", "note_sha", "prompt_sha")})
                report["model_calls"] += payload["model_calls"]
                intervals.extend([(payload["start_ns"], 1), (payload["end_ns"], -1)])
                if job["state"] != "complete":
                    continue
            if imported:
                from experiment_records import REASONS
                require(raw == encoded(saved_answer(cases[job["case_index"]], job["variant"])), "Return changed")
                job["record"] = payload["record"]
                if job["state"] != "complete" and not row["finished_at"]:
                    continue
                if job["record"]["status"] != "answered":
                    require(job["state"] == "failed" and job["error"] == REASONS[job["record"]["status"]]
                            and job["grade"] is None, "Unconfirmed answer changed")
                    continue
                if job["state"] == "failed" and job["grade"] is None:
                    continue
            grade = json.loads(job.pop("grade"))
            if not live:
                case = cases[job["case_index"]]
                if imported or hosted:
                    from experiment_judge import display_answer, judge
                    expected = judge(spec["grader"], case, payload["answer"])
                    job["answer"] = display_answer(spec["grader"], payload["answer"])
                else:
                    require(raw == encoded(saved_answer(case, job["variant"])), "Saved answer changed")
                    job["answer"] = payload["answer"]
                    expected = evaluate(spec["grader"], case, job["answer"])
                require(encoded(grade) == encoded(expected), "Saved grade changed")
            job.update(grade)
            report["graded"] += 1
            report["passed"] += int(job["passed"])
        except (ValueError, OSError, KeyError):
            job.update(state="damaged", error="Output missing or changed", grade=None)
            report["status"] = "damaged"
    report["events"] = [dict(e) for e in db.execute("""SELECT cursor,at,slot,attempt,state,detail
        FROM experiment_events WHERE run=? ORDER BY cursor""", (run,))]
    if hosted:
        from experiment_hosted import account
        account(db, report)
    if report["backend"] == "archil-exec":
        # Count overlap in recorded model intervals, never just the size of the pool.
        live_count = 0
        report["peak"] = 0
        for _, delta in sorted(intervals):
            live_count += delta
            report["peak"] = max(live_count, report["peak"])
        proofs = [e["detail"] for e in report["events"] if e["state"] == "archil_receipt"]
        try:
            require(len(proofs) <= 1 and (proofs or not report["graded"]), "Missing verification receipt")
            if proofs:
                from experiment_results import validate_receipt
                remote = checked_read(manifest, run, "archil-receipt.json", proofs[0])
                validate_receipt(manifest, run, cases, original, outputs, remote)
                extra = int(any(e["state"] == "receipt_rechecked" for e in report["events"]))
                report.update(archil_sha=proofs[0], execs=remote["execs"] + extra, units=remote["units"] + 2 * extra)
        except (ValueError, OSError, KeyError, TypeError, IndexError, RecursionError):
            report.update(status="damaged", error="Archil receipt missing or changed")
    require(report["events"], "Missing experiment history")
    report["cursor"] = report["events"][-1]["cursor"]
    if not publishing:
        check_publication(db, row, report)
    if not publishing and (not row["receipt"] or report["status"] in ("damaged", "publishing", "failed")):
        report.update(graded=0, passed=0)
        report["cases"] = [{k: v for k, v in case.items() if k not in ("returns", "saved_answers")}
                           for case in cases]
        # Retain attempt identity, never expose an unconfirmed verdict as a completed card.
        report["jobs"] = [{**{k: j[k] for k in ("slot", "case_index", "variant", "attempt", "error", "output_hash")},
                           "state": "saved" if j["state"] == "complete" else j["state"]} for j in entries]
    return report


def controller_present(home, run):
    require(re.fullmatch("[a-f0-9]{32}", run), "Invalid run ID")
    try:
        with (home / f"experiment-{run}.lock").open("rb") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
    except FileNotFoundError:
        pass
    return False


def inspect_run(home, db, row):
    try:
        report = snapshot(db, row)
        claimed = report["status"] == "queued" and "hosted" in report["manifest"]
        if (claimed or report["status"] == "running") and not controller_present(home, row["id"]):
            # The process has gone away. Keep the durable last step for reconciliation.
            report["status"] = "interrupted"
            for job in report["jobs"]:
                if job["state"] in ("running", "starting", "recovering", "verifying"):
                    job["state"] = "unknown" if report["backend"] != "local" else "interrupted"
        return report
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        return {"id": row["id"], "name": "Unreadable experiment", "status": "damaged",
                "submitted_at": row["submitted_at"], "started_at": None, "finished_at": row["finished_at"],
                "error": "Check the saved experiment library", "backend": "unknown", "total": 0,
                "jobs": [], "cases": [], "graded": 0, "passed": 0, "peak": 0, "cursor": 0}


def cancel(home, run):
    with database(home, create=True) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = get_run(db, run)
        if not row["finished_at"] and not row["canceled"]:
            db.execute("UPDATE experiments SET canceled=1 WHERE id=?", (run,))
            event(db, run, "cancel_requested")
        return not row["finished_at"]


def read_runs(home, run=None):
    with database(home) as db:
        if run is not None:
            return inspect_run(home, db, get_run(db, run))
        if not db:
            return []
        summaries = []
        for row in db.execute("SELECT * FROM experiments ORDER BY rowid DESC LIMIT 100"):
            record = inspect_run(home, db, row)
            summaries.append({key: record[key] for key in (
                "id", "name", "backend", "status", "submitted_at", "started_at", "finished_at",
                "total", "graded", "passed", "peak", "cursor")})
        return summaries
