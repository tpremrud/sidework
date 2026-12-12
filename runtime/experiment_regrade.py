"""Immutable, local-only grades over already verified outputs. No runner or provider route."""
from pathlib import Path

from experiment_grader import customs, refunds
from experiment_plan import require
from experiment_results import controller_reference
from experiment_store import checked_bytes, database, get_run, save, snapshot
from store import now
from worker import digest, encoded

RULES = {
    "refund-numbers-v1": ("refund-issued-v1", "Issued total only. Ignore the EFT and check split."),
    "refund-citations-v1": ("refund-numbers-v1", "All three amounts. Ignore citations."),
    "customs-periods-v1": ("customs-today-v1", "Today only. Ignore month to date."),
    "whitespace-count-v1": ("word-tokens-v1", "Count tokens containing a letter or digit."),
}


def measure(rule, case, answer):
    if rule == "word-tokens-v1":
        count = sum(any(c.isalnum() for c in token) for token in case["text"].split())
        reference, rows = {"words": count}, [case["text"]]
        fields = ("words",)
    elif rule == "customs-today-v1":
        reference, rows = customs(case)
        fields = ("gross_today",)
    elif rule == "refund-issued-v1":
        reference, rows = refunds(case)
        fields = ("issued",)
    else:
        reference, rows = controller_reference(case)
        fields = ("eft", "checks", "issued")
    passed = all(type(answer.get(field)) is int and answer[field] == reference[field] for field in fields)
    return {"reference": reference, "evidence": rows, "passed": passed}


def calculate(report):
    manifest = report["manifest"]
    original = manifest["spec"]["grader"]
    rule, scope = RULES[original]
    base = Path(__file__).resolve().parent
    modules = ("experiment_regrade.py", "experiment_grader.py", "experiment_results.py")
    evaluator = digest(encoded({name: digest((base / name).read_bytes()) for name in modules}))
    scores = [measure(rule, report["cases"][job["case_index"]], job["answer"])
              if job["state"] == "complete" else None for job in report["jobs"]]
    return {"run": report["id"], "version": 1, "rule": rule, "scope": scope, "evaluator": evaluator,
            "original": digest(encoded(report)), "original_rule": original, "original_passed": report["passed"],
            "outputs": [job["output_hash"] for job in report["jobs"]], "scores": scores,
            "graded": report["graded"], "total": report["total"], "model_calls": 0, "cost_usd": "0.00",
            "passed": sum(bool(score and score["passed"]) for score in scores), "file": "grade-" + rule + ".json"}


def linked(home, run, *, confirmed=None, rule=None):
    """Preview, explicitly save or reopen. A preview and a reopen are always read-only."""
    with database(home, create=confirmed is not None) as db:
        if confirmed is not None:
            db.execute("BEGIN IMMEDIATE")
        row = get_run(db, run)
        report = snapshot(db, row)
        require(row["receipt"] and report["finished_at"] and report["status"] in ("complete", "incomplete", "canceled")
                and report["graded"] > 0, "Restore the original graded outputs first")
        grade = calculate(report)
        raw = encoded(grade)
        checksum = digest(raw)
        require(rule is None or rule == grade["rule"], "Unknown saved grade")
        require(confirmed is None or confirmed == checksum, "Review the changed grade first")
        saved = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='experiment_grades'").fetchone():
            saved = db.execute("SELECT * FROM experiment_grades WHERE run=? AND rule=?",
                               (run, grade["rule"])).fetchone()
        if saved:
            try:
                require(saved["checksum"] == checksum, "Grade changed")
                checked_bytes(report["manifest"], run, grade["file"], checksum)
            except (OSError, ValueError):
                raise ValueError("Restore the linked grade and its evaluator") from None
        if confirmed is None and rule is None:
            return {**grade, "digest": checksum, "saved": bool(saved)}
        if not saved:
            require(confirmed is not None, "Save the linked grade first")
            save(report["manifest"], run, grade["file"], raw)
            db.execute("INSERT INTO experiment_grades(run,rule,checksum,at) VALUES(?,?,?,?)",
                       (run, grade["rule"], checksum, now()))
            db.commit()
            return linked(home, run, rule=grade["rule"])
        for job, score in zip(report["jobs"], grade["scores"]):
            if score:
                job.update(original_passed=job["passed"], **score)
        report.update(grade={**grade, "digest": checksum, "at": saved["at"]}, passed=grade["passed"],
                      original_model_calls=report["model_calls"], model_calls=0)
        return report
