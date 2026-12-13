"""Data-only assignments. Only the controller owns the source manifest, scorer and results path."""
from pathlib import Path
import re
from uuid import uuid4

from experiment_catalog import NOTE, NOTE_HASH, pinned
from experiment_plan import plan, require
from experiment_producer import task_text
from experiment_store import check_return_folder, checked_bytes, database, save
from worker import digest, encoded

BUNDLED = Path(__file__).resolve().parents[1] / "examples/experiments"


def closed(properties):
    return {"type": "object", "additionalProperties": False,
            "properties": properties, "required": list(properties)}


def answer_schema(manifest):
    numbers = closed({field: {"type": "integer"} for field in manifest["display"]["labels"]})
    if manifest["spec"]["grader"] != "refund-citations-v1":
        return numbers
    cell = closed({"row": {"type": "string"}, "column": {"type": "string"}, "value": {"type": "integer"}})
    return closed({"evidence": {"type": "array", "items": cell}, "numbers": numbers})


def assignment(manifest, cases, run):
    spec = manifest["spec"]
    variants = [arm["id"] for arm in spec["variants"]]
    schema = answer_schema(manifest)
    items = []
    for case in cases:
        # Use an allowlist. A new internal field must never silently enter an agent's input.
        data = {"units": case["units"]}
        citations = spec["grader"] == "refund-citations-v1"
        if citations:
            data["rows"] = [{k: row[k] for k in ("id", "table", "side", "label", "cells")} for row in case["rows"]]
        else:
            data.update({name: case[name] for name in manifest["display"]["fields"].split()})
        for variant in variants:
            note = ""
            if variant == "with-note" and spec["task"] != "word-count-v1":
                note = pinned(BUNDLED, NOTE, NOTE_HASH).decode()
            if citations:
                question = task_text({"case": case, "prompt": spec["prompt"]}, note)
            else:
                question = manifest["display"]["question"] + "\n" + encoded(data).decode()
                if note:
                    question += "\nEarlier analyst note:\n" + note
            item = {"id": f"job-{len(items) + 1}", "case_id": case["case_id"], "variant": variant,
                    "attempt": 1, "input": question, "data": data, "schema": schema,
                    "max_output_tokens": spec["limits"].get("max_output_tokens", 1024)}
            item["input_sha256"] = digest(encoded([run, spec["task"], item]))
            items.append(item)
    return {"version": "sidework.task/1", "run": run, "task": spec["task"],
            "dataset_sha256": digest(encoded([item["data"] for item in items[::len(variants)]])),
            "case_ids": manifest["case_ids"], "variants": variants, "items": items}


def export(home, path, reviewed, key):
    manifest, cases = plan(path)
    require(manifest["digest"] == reviewed, "Inputs changed. Refresh the preview.")
    require(re.fullmatch("[0-9a-f]{32}", key), "Use a new export key")
    with database(home, create=True) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT * FROM experiment_exports WHERE confirmation=?", (key,)).fetchone()
        run = previous["id"] if previous else uuid4().hex
        data = encoded(assignment(manifest, cases, run))
        checksum = digest(data)
        if previous:
            require(previous["plan"] == reviewed and previous["task"] == checksum,
                    "This export belongs to a different assignment")
            try:
                checked_bytes(manifest, run, "task.json", checksum)
            except (ValueError, OSError):
                raise ValueError("Exported task missing or different. Restore the original file.") from None
        else:
            db.execute("INSERT INTO experiment_exports(id,confirmation,plan,task) VALUES(?,?,?,?)",
                       (run, key, reviewed, checksum))
            save(manifest, run, "task.json", data)
    return {"id": run, "path": str(Path(manifest["results"]) / run / "task.json"),
            "task_sha256": checksum, "jobs": manifest["jobs"], "model_calls": 0}


def recheck_return(manifest, raw):
    """The confirmation may have waited for another SQLite writer after the preview."""
    from experiment_records import read_return
    try:
        source, _ = plan(manifest["reads"][0])
        name, current, _ = read_return(manifest["reads"][-1])
    except (OSError, ValueError):
        raise ValueError("Inputs changed. Review the return again.") from None
    require(source["digest"] == manifest["exchange"]["plan"] and current == raw and name == manifest["reads"][-1],
            "Inputs changed. Review the return again.")


def review(home, path, answer_file):
    from experiment_judge import version
    from experiment_records import read_return, validate_return
    manifest, cases = plan(path)
    name, raw, bundle = read_return(answer_file)
    run = bundle["run"]
    with database(home) as db:
        require(db and db.execute("SELECT 1 FROM sqlite_master WHERE name='experiment_exports'").fetchone(),
                "Open the library that exported this task")
        row = db.execute("SELECT * FROM experiment_exports WHERE id=?", (run,)).fetchone()
        require(row and row["plan"] == manifest["digest"], "Unknown assignment or changed inputs")
        require(row["task"] == bundle["task_sha256"], "Returned task hash does not match")
        submitted = db.execute("SELECT 1 FROM experiments WHERE id=?", (run,)).fetchone()
    task = assignment(manifest, cases, run)
    try:
        require(checked_bytes(manifest, run, "task.json", row["task"]) == encoded(task), "Task changed")
    except (ValueError, OSError):
        raise ValueError("Restore the exported task file") from None
    if not submitted:  # Repeated delivery must still identify an existing confirmation.
        check_return_folder(manifest, run)
    outputs = validate_return(task, bundle)
    frozen = []
    stride = len(task["variants"])
    for i, case in enumerate(cases):
        values = {v["variant"]: v for v in outputs[i * stride:(i + 1) * stride]}
        frozen.append({**{k: v for k, v in case.items() if k != "saved_answers"}, "returns": values})
    # An exchange has its own local compute contract. It cannot inherit a provider or a reservation.
    spec = {k: manifest["spec"][k] for k in ("version", "task", "grader", "results")}
    spec.update(name="Imported " + manifest["spec"]["name"][:80], runner="grade-returned-v1",
                variants=[{"id": v} for v in task["variants"]], dataset={"path": "task.json", "cases": len(cases)},
                compute={"backend": "local", "max_parallel": 2, "timeout_seconds": 15, "retries_per_job": 0},
                limits={"max_jobs": manifest["jobs"], "max_cost_usd": "0.00"})
    hashes = {"yaml": manifest["hashes"]["yaml"], "data": task["dataset_sha256"], "assignment": row["task"],
              "returned": digest(raw), "cases": digest(encoded(frozen)),
              "grader": version()}
    result = {k: manifest[k] for k in ("display", "case_ids", "results", "jobs", "sources") if k in manifest}
    result.update(spec=spec, hashes=hashes, model_calls=0, cost_usd="0.00", provenance="User-supplied",
                  reads=[*manifest["reads"], str(Path(manifest["results"]) / run / "task.json"), name],
                  exchange={"run": run, "plan": row["plan"], "producer": bundle["producer"]},
                  received=len(bundle["answers"]), available=sum(x["answer"] is not None for x in outputs))
    return {**result, "digest": digest(encoded(result))}, frozen, raw
