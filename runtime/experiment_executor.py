"""One detached, bounded controller for exactly one confirmed experiment."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

from experiment_plan import require
from experiment_store import (checked_bytes, checked_read, database, event, frozen, get_run, jobs, move, output_name,
                              pending_publication, publish_return, result_dir, save, saved_answer, snapshot)
from store import now
from worker import digest, encoded

GRADER = Path(__file__).with_name("experiment_grader.py")


@contextmanager
def controller(home, run):
    with (home / f"experiment-{run}.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("This experiment already has a controller") from None
        yield


def launch(home, run):
    env = {"SIDEWORK_DATA_DIR": str(home.parent), "PATH": os.environ.get("PATH", os.defpath)}
    for name in ("SIDEWORK_EXPERIMENT_RELEASE", "SIDEWORK_ARCHIL_DISK_ID", "ARCHIL_REGION"):
        if name in os.environ:
            env[name] = os.environ[name]
    subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("sidework.py")), "experiment", "work", run],
                     env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def score(manifest, case, answer):
    spec = manifest["spec"]
    if "exchange" in manifest or "hosted" in manifest:
        from experiment_judge import version
        grader, checksum = GRADER.with_name("experiment_judge.py"), version()
    else:
        grader, checksum = GRADER, digest(GRADER.read_bytes())
    require(checksum == manifest["hashes"]["grader"], "Scorer changed")
    source = {k: v for k, v in case.items() if k not in ("saved_answers", "returns")}
    data = encoded({"case": source, "answer": answer, "grader": spec["grader"]})
    result = subprocess.run([sys.executable, "-I", "-B", str(grader)], input=data, env={},
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
                            timeout=spec["compute"]["timeout_seconds"])
    return json.loads(result.stdout)


def run_local(home, manifest, cases, job):
    with database(home, create=True) as db:
        try:
            run = job["run"]
            case = cases[job["case_index"]]
            output = saved_answer(case, job["variant"])
            answer = output["answer"]
            data = encoded(output)
            published = False
            if job["state"] == "queued":
                move(db, job, "starting")
                if job["state"] == "canceled":
                    return
            else:
                move(db, job, "recovering")
                try:
                    checked_read(manifest, run, output_name(job), digest(data))
                    published = True
                except FileNotFoundError:
                    if job["output_hash"]:
                        raise
            if not published:
                if get_run(db, run)["canceled"]:
                    move(db, job, "canceled")
                    return
                move(db, job, "running")
                save(manifest, run, output_name(job), data)
            move(db, job, "saved", output_hash=digest(data))
            if "record" in output and output["record"]["status"] != "answered":
                from experiment_records import REASONS
                move(db, job, "failed", error=REASONS[output["record"]["status"]])
                return
            move(db, job, "verifying")
            grade = score(manifest, case, answer)
            move(db, job, "complete", grade=grade)
        except (OSError, ValueError, subprocess.SubprocessError):
            move(db, job, "failed", error="Could not save or verify this answer")


def finish(db, run, manifest):
    # Verify the destination before recording intent, including runs where all jobs failed.
    with result_dir(manifest, run, create=True):
        pass
    with db:
        db.execute("BEGIN IMMEDIATE")
        entries = jobs(db, run)
        require(entries and all(j["state"] in ("complete", "failed", "canceled") for j in entries),
                "Check unfinished work before publishing")
        status = "complete" if all(j["state"] == "complete" for j in entries) else "incomplete"
        if any(j["state"] == "canceled" for j in entries):
            status = "canceled"
        db.execute("UPDATE experiments SET status=?,finished_at=? WHERE id=?", (status, now(), run))
        event(db, run, status)
        report = snapshot(db, get_run(db, run), publishing=True)
        require(report["status"] == status, "Check the saved outputs")
        db.execute("UPDATE experiments SET receipt=? WHERE id=?", (digest(encoded(report)), run))
        db.execute("INSERT INTO experiment_publications VALUES(?)", (run,))
    publish(db, run, manifest)


def publish(db, run, manifest):
    # Commit the exact intended bytes first. Restart must reuse the same completion timestamp.
    row = get_run(db, run)
    data = encoded(snapshot(db, row, publishing=True))
    require(digest(data) == row["receipt"], "Pending receipt changed")
    try:
        checked_bytes(manifest, run, "receipt.json", row["receipt"])
    except FileNotFoundError:
        save(manifest, run, "receipt.json", data)
    with db:
        db.execute("DELETE FROM experiment_publications WHERE run=?", (run,))


def interruption_reason(error):
    """Record only approved descriptions. Provider errors can contain paths or connection details."""
    from experiment_transport import Uncertain
    if isinstance(error, Uncertain):
        return "Call unconfirmed. No retry."
    if isinstance(error, OSError):
        return "Check storage and access"
    if type(error) is ValueError:
        if error.args == ("Archil reservation expired",):
            return "Reservation expired"
        if error.args == ("Restore the queue matching the recorded calls",):
            return "Restore the original queue"
        if error.args == ("Restore the approved controller",):
            return "Controller changed"
    return "Check reservation and files"


def work(home, run):
    with database(home, create=True) as db:
        row = get_run(db, run)
        with controller(home, row["id"]):
            row = get_run(db, run)
            manifest, cases, entries = frozen(db, row)
            if pending_publication(db, run):
                return publish(db, run, manifest)
            if row["finished_at"] or snapshot(db, row)["status"] == "damaged":
                return
            if "exchange" in manifest and row["status"] == "queued":
                publish_return(db, manifest, run)
            with db:
                db.execute("""UPDATE experiments SET started_at=coalesce(started_at,?),status='running'
                              WHERE id=?""", (now(), run))
                event(db, run, "started")
            if "hosted" in manifest:
                from experiment_hosted import settle
                return settle(db, run, manifest, cases)
            if manifest["spec"]["compute"]["backend"] == "archil-exec":
                from experiment_remote import execute
                try:
                    if execute(home, db, run, manifest, cases):
                        finish(db, run, manifest)
                except Exception as error:
                    # Do not destroy a pending publication or the last durable step on provider errors.
                    with db:
                        if not get_run(db, run)["finished_at"]:
                            event(db, run, "interrupted", detail=interruption_reason(error))
                return
            try:
                pending = [j for j in entries if j["state"] not in ("complete", "failed", "canceled")]
                with ThreadPoolExecutor(max_workers=manifest["spec"]["compute"]["max_parallel"]) as pool:
                    futures = [pool.submit(run_local, home, manifest, cases, j) for j in pending]
                    for future in futures:
                        future.result()
                finish(db, run, manifest)
            except (OSError, ValueError):
                if pending_publication(db, run):
                    return  # Resume only publication, retaining the committed digest and timestamp.
                with db:
                    db.execute("UPDATE experiments SET status='failed',finished_at=? WHERE id=?", (now(), run))
                    event(db, run, "failed", detail="Could not publish the verified receipt")
