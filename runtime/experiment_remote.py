"""Resume individual Archil dispatches by reserved operation, never by resending a command."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json

from experiment_catalog import assignment, controller_hash
from experiment_disk import ANSWER_LIMIT, RECEIPT, Vault
from experiment_operator import checks
from experiment_plan import require
from experiment_release import Release
from experiment_results import compare, receipt
from experiment_store import database, event, get_run, jobs, move, output_name, save
from experiment_transport import Uncertain, call, connection
from experiment_verifier import verify
from store import now
from worker import digest, encoded


def out(run, slot):
    return f"out/{run}/job-{slot}-attempt-1"


def pending(call_record):
    return call_record and call_record["status"] in ("sending", "running", "unknown")


def reconcile(vault, operation, folder, case, expected):
    """A timeout alone never proves completion. Require the command's last durable write as well."""
    with vault.release.update() as state:
        record = state["calls"][operation].copy()
    last = record.get("returned", record.get("started", record["submitted"]))
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds()
    if age < 310:
        raise Uncertain("Check the original dispatch after the worker deadline")
    try:
        proof = vault.read(folder + "/answer.json")
        seal = vault.read(folder + "/finished.sha256")
        require(seal == digest(proof).encode(), "The saved answer was not sealed")
        verify(case, proof, expected)
    except (OSError, ValueError, KeyError):
        raise Uncertain("The original attempt has no verified output") from None
    with vault.release.update() as state:
        original = state["calls"][operation]
        require(original == record, "Status changed during reconciliation")
        original.update(prior=record["status"], status="completed", output=digest(proof),
                        reconciled=True, recovered_at=now())
    return digest(proof)


def produce(home, client, vault, job, case):
    run, slot = job["run"], job["slot"]
    release = vault.release
    manifest = release.manifest
    operation = "producer-" + str(slot)
    folder = out(run, slot)
    inputs = f"requests/{run}/job-{slot}"
    request, expected = assignment(manifest, case, run, slot)
    with database(home, create=True) as db:
        record = release.read()["calls"].get(operation)
        if job["state"] == "queued":
            move(db, job, "starting")
            if job["state"] == "canceled":
                return
        else:
            move(db, job, "recovering")
        require(job["attempt"] == 1, "Only the original attempt may be checked")
        try:
            if not record:
                require(not job["output_hash"], "Missing dispatch record")
                vault.put(inputs + "/request.json", request)
                vault.put(folder + "/reserved", b"1")
                vault.reserve(folder + "/answer.json", ANSWER_LIMIT)
                vault.reserve(folder + "/finished.sha256", 64)
                paths = {"model": "model", "runner": "runner", "input": inputs, "output": folder}
                hashes = {"runner/producer.py": manifest["hashes"]["runner"], "input/request.json": digest(request)}
                hashes.update({"model/" + k: v for k, v in manifest["assets"].items()})
                if expected["note_sha"]:
                    paths["note"] = "note"
                    hashes["note/analyst.md"] = expected["note_sha"]
                command = checks(hashes, "exec python3 -I -B /mnt/archil/runner/producer.py")
                if get_run(db, run)["canceled"]:
                    move(db, job, "canceled")
                    return
                checksum = call(client, vault.disk, release, operation, command, paths,
                                lambda: move(db, job, "running"))
            elif pending(record):
                checksum = reconcile(vault, operation, folder, case, expected)
            elif record["status"] == "completed":
                checksum = record["output"]
            else:
                move(db, job, "failed", error="Worker exited without a confirmed answer")
                return
            raw = vault.read(folder + "/answer.json")
            require(digest(raw) == checksum and vault.read(folder + "/finished.sha256") == checksum.encode(),
                    "Saved bytes disagree with worker confirmation")
            verify(case, raw, expected)
            require(job["output_hash"] in (None, checksum), "An earlier answer has a different digest")
            vault.pin_worker_output(folder, checksum, len(raw))
            save(manifest, run, output_name(job), raw)
            move(db, job, "saved", output_hash=checksum)
        except Uncertain:
            move(db, job, "unknown", error="Checking previous attempt. No retry.")
        except ValueError:
            record = release.read()["calls"].get(operation)
            if record and record["status"] == "failed":
                move(db, job, "failed", error="Worker ended before verified output")
            else:
                raise


def cached_or_send(client, vault, name, command, mounts):
    calls = vault.release.read()["calls"]
    previous = calls.get(name)
    if previous and previous["status"] == "expired-read":
        name += "-readback"
        previous = calls.get(name)
    if previous:
        require(previous["status"] == "completed", "Verify the previous read-only command before proceeding")
        return previous["output"]
    return call(client, vault.disk, vault.release, name, command, mounts)


def reject_response(release, operation):
    # The acknowledged bytes are immutable. Preserve them and record why resume must stop.
    with release.update() as state:
        calls = state["calls"]
        call = calls.get(operation + "-readback", calls[operation])
        require(call["status"] == "completed", "Check the original response")
        state["rejected_check"] = operation
    raise ValueError("Confirmed response disagrees with the saved evidence")


def review(db, client, vault, run, case, index, pair):
    manifest = vault.release.manifest
    doc = {"case": case, "expected": {}}
    inputs = f"checks/{run}/case-{index}"
    paths = {"verify": "verify", "input": inputs}
    hashes = {"verify/verifier.py": manifest["hashes"]["grader"]}
    outputs = {}
    for job in pair:
        slot = job["slot"]
        key = str(slot)
        move(db, job, "verifying")
        _, expected = assignment(manifest, case, run, slot)
        doc["expected"][key] = expected
        folder = out(run, slot)
        paths["slot" + key] = folder
        data = vault.read(folder + "/answer.json")
        require(digest(data) == job["output_hash"], "Answer changed before verification")
        outputs[key] = data
        hashes[f"slot{slot}/answer.json"] = job["output_hash"]
    instructions = encoded(doc)
    vault.put(inputs + "/checks.json", instructions)
    hashes["input/checks.json"] = digest(instructions)
    command = checks(hashes, "exec python3 -I -B /mnt/archil/verify/verifier.py")
    if stopped(db, run):
        return None
    response = cached_or_send(client, vault, f"verify-{index}", command, paths)
    try:
        return compare(doc, outputs, response)
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        reject_response(vault.release, f"verify-{index}")


def accept(db, run, results, checksum, calls):
    """A crash either leaves all grades pending or commits the checked set together."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        for job in jobs(db, run):
            result = results.get(str(job["slot"]))
            if result is None:
                continue
            grade, reason = (None, result["error"]) if "error" in result else (json.dumps(result), None)
            state = "failed" if reason else "complete"
            changed = db.execute("""UPDATE experiment_jobs SET state=?, grade=?, error=?
                WHERE run=? AND slot=? AND state='verifying' AND attempt=1 AND output_hash=?""",
                                 (state, grade, reason, run, job["slot"], job["output_hash"]))
            require(changed.rowcount == 1, "The verified job changed")
            event(db, run, state, job, reason)
        if "confirm-receipt-readback" in calls:
            event(db, run, "receipt_rechecked", detail="One additional read-only receipt confirmation")
        event(db, run, "archil_receipt", detail=checksum)


def stopped(db, run):
    if not get_run(db, run)["canceled"]:
        return False
    for job in jobs(db, run):
        if job["state"] not in ("complete", "canceled", "failed", "unknown"):
            move(db, job, "canceled", error="Stopped before verification" if job["output_hash"] else None)
    return True


def verify_saved(db, client, vault, run, cases, entries):
    release = vault.release
    manifest = release.manifest
    reports, results, workers = [], {}, set()
    for index, case in enumerate(cases):
        pair = [j for j in entries if j["case_index"] == index and j["state"] == "saved"]
        if not pair:
            continue
        if stopped(db, run):
            return
        reviewed = review(db, client, vault, run, case, index, pair)
        if reviewed is None:
            return
        report, grades = reviewed
        ids = {report["verifier"], *(entry["worker"] for entry in report["entries"].values())}
        if workers.intersection(ids):
            reject_response(release, f"verify-{index}")
        workers.update(ids)
        reports.append(report)
        results.update(grades)
    if not results or stopped(db, run):
        return
    data = receipt(manifest, run, reports, results, release.read()["calls"])
    checksum = digest(data)
    vault.put(RECEIPT, data)
    command = checks({RECEIPT: checksum}, "printf " + checksum)
    if stopped(db, run):
        return
    result = cached_or_send(client, vault, "confirm-receipt", command, {"receipt": "receipt"})
    if result != checksum:
        reject_response(release, "confirm-receipt")
    require(vault.read(RECEIPT) == data, "Final read-only verification disagreed")
    save(manifest, run, "archil-receipt.json", data)
    accept(db, run, results, checksum, release.read()["calls"])
    release.transition("claimed", "verified")


def finish_failed_check(db, release, run):
    """A terminal failure or rejected reply cannot succeed by resuming the same operation."""
    state = release.read()
    failed = next((k for k, v in state["calls"].items() if k.startswith(("verify-", "confirm-receipt"))
                   and v["status"] == "failed"), state.get("rejected_check"))
    if not failed:
        return False
    release.ensure_stopped()
    entries = jobs(db, run)
    for job in entries:
        producer = state["calls"].get("producer-" + str(job["slot"]), {})
        saved = (producer.get("status") == "completed" and job["output_hash"]
                 and producer.get("output") == job["output_hash"]
                 and job["state"] in ("saved", "verifying", "recovering", "failed"))
        failed_worker = producer.get("status") == "failed" and job["state"] == "failed" and not job["output_hash"]
        require(job["attempt"] == 1 and (saved or failed_worker), "Restore the queue matching the recorded calls")
    step = "Verification" if failed.startswith("verify-") else "Receipt confirmation"
    for job in entries:
        if job["state"] in ("saved", "verifying", "recovering"):
            move(db, job, "failed", error=step + " failed. Answer preserved.")
    return True


def execute(home, db, run, manifest, cases):
    # Closed grants still permit a purely local receipt for already settled calls.
    release = Release(manifest, cleanup=True)
    require(controller_hash() == manifest["hashes"]["controller"], "Restore the approved controller")
    with release.update() as state:
        release.consistent(state)
    if get_run(db, run)["canceled"] and all(j["state"] == "queued" for j in jobs(db, run)):
        # The local queue may have been committed just before a crash in grant registration.
        require(set(state["calls"]) == {"stage"} and state["calls"]["stage"]["status"] == "completed",
                "Reconcile the original call before canceling")
        return stopped(db, run)
    release.bound(home, run)
    proof = db.execute("SELECT detail FROM experiment_events WHERE run=? AND state='archil_receipt'", (run,)).fetchone()
    if proof:
        calls = release.read()["calls"]
        confirmation = calls.get("confirm-receipt-readback", calls["confirm-receipt"])
        require(proof["detail"] == confirmation["output"], "Receipt changed")
        if release.read()["phase"] == "claimed":
            release.transition("claimed", "verified")
        return True
    if finish_failed_check(db, release, run):
        return True
    previous = release.binding
    release = Release(manifest)  # Require a fresh grant before opening any provider connection.
    require(release.binding == previous, "Reservation changed")
    release.bound(home, run)
    release.queue = (home, run)
    with connection(release) as (client, disk):
        vault = Vault(disk, release)
        with vault.session():
            release.bound(home, run)
            entries = jobs(db, run)
            with ThreadPoolExecutor(manifest["spec"]["compute"]["max_parallel"]) as pool:
                futures = []
                for slot in manifest["order"]:
                    job = entries[slot]
                    if job["state"] not in ("complete", "failed", "canceled"):
                        futures.append(pool.submit(produce, home, client, vault, job, cases[job["case_index"]]))
                for result in futures:
                    result.result()
            entries = jobs(db, run)
            if any(j["state"] == "unknown" for j in entries):
                return False
            release.ensure_stopped()
            if stopped(db, run):
                return True
            if release.doc["checkpoint_after_save"] and any(j["state"] == "saved" for j in entries):
                with release.update() as state:
                    if not state.get("checkpoint_done"):
                        state["checkpoint_done"] = now()
                        with db:
                            event(db, run, "paused_after_save", detail="Saved on Archil. Resume to verify.")
                        return False
            try:
                verify_saved(db, client, vault, run, cases, entries)
            except ValueError:
                if not finish_failed_check(db, release, run):
                    raise
            return True
