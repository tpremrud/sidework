"""Optional daily citation review. The original verifier and linked grades are byte-pinned."""
import json

from experiment_judge import fingerprint
from experiment_plan import require
from experiment_store import checked_bytes, database, get_run, output_name, save, snapshot
from experiment_verifier import check, unique
from store import now
from worker import digest, encoded

RULE = "refund-daily-case-v2"
ORIGINAL = "refund-citations-v1"
SCOPE = "All amounts and 6 cells. Accept today and Today."


def measure(case, answer):
    """Change only this column spelling in memory. Keep the verifier's exact six-row test."""
    cells = [{**c, "column": "today"} if type(c) is dict and c.get("column") == "Today" else c
             for c in answer["evidence"]]
    return check(case, encoded({**answer, "evidence": cells}))


def scores_for(report):
    if (not report["finished_at"] or not report["graded"]
            or report["manifest"]["spec"]["grader"] != ORIGINAL):
        return None
    scores, cited = [], False
    for job in report["jobs"]:
        if job["state"] != "complete":
            scores.append(None)
            continue
        # Display strings can be truncated or filtered. Only use the bound submission.
        raw = checked_bytes(report["manifest"], report["id"], output_name(job), job["output_hash"])
        data = json.loads(raw, object_pairs_hook=unique)
        answer = (json.loads(data["raw"], object_pairs_hook=unique)
                  if report["backend"] == "archil-exec" else data["answer"])
        cited |= bool(answer["evidence"])
        score = measure(report["cases"][job["case_index"]], answer)
        require(score["reference"] == job["reference"], "Source calculations disagree")
        scores.append(score)
    return scores if cited else None


def explain(report):
    """Annotate only a verified original read. This annotation never enters a receipt."""
    scores = scores_for(report)
    if scores is None:
        return report
    changed = [job["slot"] for job, score in zip(report["jobs"], scores)
               if score and score["passed"] and not job["passed"]]
    return {**report, "daily": {"rule": RULE, "spelling_only": changed}}


def calculate(report, receipt):
    scores = scores_for(report)
    require(scores, "This rule needs saved daily refund citations")
    return {"run": report["id"], "version": 2, "rule": RULE, "scope": SCOPE,
            "evaluator": fingerprint("experiment_daily.py", "experiment_verifier.py"),
            "original": receipt, "original_rule": ORIGINAL, "original_passed": report["passed"],
            "outputs": [job["output_hash"] for job in report["jobs"]], "scores": scores,
            "graded": report["graded"], "total": report["total"], "model_calls": 0, "cost_usd": "0.00",
            "passed": sum(bool(score and score["passed"]) for score in scores), "file": "grade-" + RULE + ".json"}


def linked(home, run, *, confirmed_digest=None, reopen=False):
    """Keep the byte-fingerprinted v1 implementation and its saved checksums untouched."""
    with database(home, create=confirmed_digest is not None) as db:
        if confirmed_digest is not None:
            db.execute("BEGIN IMMEDIATE")
        row = get_run(db, run)
        report = snapshot(db, row)
        require(row["receipt"] and report["status"] in ("complete", "incomplete", "canceled")
                and report["finished_at"] and report["graded"] > 0 and digest(encoded(report)) == row["receipt"],
                "Restore the original graded outputs first")
        grade = calculate(report, row["receipt"])
        raw = encoded(grade)
        checksum = digest(raw)
        require(confirmed_digest is None or confirmed_digest == checksum, "Review the changed grade first")
        saved = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='experiment_grades'").fetchone():
            saved = db.execute("SELECT * FROM experiment_grades WHERE run=? AND rule=?", (run, RULE)).fetchone()
        if saved:
            try:
                require(saved["checksum"] == checksum, "Grade changed")
                checked_bytes(report["manifest"], run, grade["file"], checksum)
            except (OSError, ValueError):
                raise ValueError("Restore the linked grade and its evaluator") from None
        if confirmed_digest is None and not reopen:
            return {**grade, "digest": checksum, "saved": bool(saved)}
        if not saved:
            require(confirmed_digest is not None, "Save the linked grade first")
            save(report["manifest"], run, grade["file"], raw)
            db.execute("INSERT INTO experiment_grades(run,rule,checksum,at) VALUES(?,?,?,?)",
                       (run, RULE, checksum, now()))
            db.commit()
            return linked(home, run, reopen=True)
        for job, score in zip(report["jobs"], grade["scores"]):
            if score:
                job.update(original_passed=job["passed"], **score)
        report.update(grade={**grade, "digest": checksum, "at": saved["at"]}, passed=grade["passed"],
                      original_model_calls=report["model_calls"], model_calls=0)
        return report
