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
from experiment_store import database, event, get_run, jobs, move, output_name, save, snapshot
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
    subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("sidework.py")), "experiment", "work", run],
                     env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def score(manifest, case, answer):
    spec = manifest["spec"]
    require(digest(GRADER.read_bytes()) == manifest["hashes"]["grader"], "Scorer changed")
    source = {k: v for k, v in case.items() if k != "saved_answers"}
    data = encoded({"case": source, "answer": answer, "grader": spec["grader"]})
    result = subprocess.run([sys.executable, "-I", "-B", str(GRADER)], input=data, env={},
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
                            timeout=spec["compute"]["timeout_seconds"])
    return json.loads(result.stdout)


def run_local(home, manifest, cases, job):
    with database(home, create=True) as db:
        try:
            run = job["run"]
            if job["state"] == "queued":
                move(db, job, "starting")
                if job["state"] == "canceled":
                    return
            else:
                move(db, job, "recovering")
            case = cases[job["case_index"]]
            answer = case["saved_answers"][job["variant"]]
            move(db, job, "running")
            data = encoded({"case_id": case["case_id"], "variant": job["variant"], "answer": answer})
            checksum = save(manifest, run, output_name(job), data)
            move(db, job, "saved", output_hash=checksum)
            move(db, job, "verifying")
            grade = score(manifest, case, answer)
            move(db, job, "complete", grade=grade)
        except (OSError, ValueError, subprocess.SubprocessError):
            move(db, job, "failed", error="Could not save or verify this answer")


def finish(db, run, manifest):
    with db:
        db.execute("BEGIN IMMEDIATE")
        entries = jobs(db, run)
        status = "complete" if all(j["state"] == "complete" for j in entries) else "incomplete"
        if any(j["state"] == "canceled" for j in entries):
            status = "canceled"
        db.execute("UPDATE experiments SET status=?,finished_at=? WHERE id=?", (status, now(), run))
        event(db, run, status)
        report = snapshot(db, get_run(db, run))
        require(report["status"] == status, "Check the saved outputs")
        checksum = save(manifest, run, "receipt.json", encoded(report))
        db.execute("UPDATE experiments SET receipt=? WHERE id=?", (checksum, run))


def work(home, run):
    with database(home, create=True) as db:
        row = get_run(db, run)
        with controller(home, row["id"]):
            row = get_run(db, run)
            if row["finished_at"]:
                return
            manifest, cases = json.loads(row["manifest"]), json.loads(row["cases"])
            with db:
                db.execute("""UPDATE experiments SET started_at=coalesce(started_at,?),status='running'
                              WHERE id=?""", (now(), run))
                event(db, run, "started")
            try:
                pending = [j for j in jobs(db, run) if j["state"] not in ("complete", "failed", "canceled")]
                with ThreadPoolExecutor(max_workers=manifest["spec"]["compute"]["max_parallel"]) as pool:
                    futures = [pool.submit(run_local, home, manifest, cases, j) for j in pending]
                    for future in futures:
                        future.result()
                finish(db, run, manifest)
            except (OSError, ValueError):
                with db:
                    db.execute("UPDATE experiments SET status='failed',finished_at=? WHERE id=?", (now(), run))
                    event(db, run, "failed", detail="Could not publish the verified receipt")
