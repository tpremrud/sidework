"""Compare a fresh VM's proof to the saved bytes and a second calculation on the controller."""
import json

from experiment_grader import refunds
from experiment_plan import require
from experiment_verifier import batch, unique
from worker import encoded


def controller_reference(case):
    cells = {row["id"]: row["cells"]["today"] for row in case["rows"]}
    normalized = {"table_II": {}, "table_V": {}}
    for field, group in (("business", "BUS"), ("individual", "IND")):
        for table in ("II", "V"):
            normalized["table_" + table][field + "_eft"] = cells[table + "_" + group + "_EFT"]
        normalized["table_V"][field + "_checks"] = cells["V_" + group + "_CHECK"]
    # The controller uses II for EFT. The verifier uses V and checks the repeated EFT rows.
    return refunds(normalized)


def compare(doc, outputs, response):
    reply = json.loads(response, object_pairs_hook=unique)
    expected = batch(doc, outputs, reply["verifier"])
    require(encoded(reply) == encoded(expected), "Independent verification disagreed with the saved answers")
    reference, evidence = controller_reference(doc["case"])
    results = {}
    case = doc["case"]
    for slot, verified in expected["entries"].items():
        grade = verified["grade"]
        proof = json.loads(outputs[slot])
        if grade is None:
            results[slot] = {"error": proof["error"] or "Saved output was not a structured answer"}
            continue
        require(encoded(grade["reference"]) == encoded(reference), "Independent source calculations disagree")
        answer = json.loads(proof["raw"], object_pairs_hook=unique)
        # Only registered rows, columns and integers can reach navigation or the retained receipt.
        row_ids = {r["id"] for r in case["rows"]}
        fields = {k: v for k, v in answer["numbers"].items() if k in reference and type(v) is int}
        cited = []
        for c in answer["evidence"][:12]:
            if (type(c) is dict and type(c.get("row")) is str and c["row"] in row_ids
                    and c.get("column") in ("today", "mtd", "fytd") and type(c.get("value")) is int):
                cited.append(f"{c['row']} · {c['column']} · {c['value']:,}")
        results[slot] = {**grade, "answer": fields, "evidence": evidence, "citations": cited,
                         "verifier": expected["verifier"]}
    return expected, results


def receipt(manifest, run, reports, results, calls):
    spec = manifest["spec"]
    # A lost reply to the final read cannot change already published bytes.
    # The local event log accounts for this optional extra read.
    names = (set(calls) | {"confirm-receipt"}) - {"confirm-receipt-readback"}
    data = {
        "version": 1, "run": run, "plan": manifest["digest"], "hashes": manifest["hashes"],
        "case_ids": manifest["case_ids"], "source_sha256": [s["pdf_sha256"] for s in manifest["sources"]],
        "definition": {k: spec[k] for k in ("task", "runner", "model", "variants", "grader", "compute")},
        "assets": manifest["assets"], "order_seed": manifest["order_seed"], "order": manifest["order"],
        "decoding": manifest["decoding"], "max_cost_usd": manifest["cost_usd"], "limits": manifest["limits"],
        "checks": reports, "submitted": {k: v.get("answer") for k, v in results.items()},
        "operations": sorted(names), "execs": len(names), "units": 2 * len(names),
    }
    return encoded(data)


def validate_receipt(manifest, run, cases, jobs, outputs, remote):
    """Recompute accepted grades before publication and on reopen, without rereading the input folder."""
    from experiment_catalog import request_for
    from worker import digest
    require(remote["run"] == run and remote["plan"] == manifest["digest"], "Wrong verification receipt")
    accepted, workers = {}, set()
    for report in remote["checks"]:
        members = report["entries"]
        slots = list(members)
        require(slots and not set(slots).intersection(accepted) and set(slots) <= set(outputs),
                "Verification coverage changed")
        index = int(slots[0]) // 2
        expected = {}
        for key, result in members.items():
            slot = int(key)
            require(slot // 2 == index and result["sha256"] == jobs[slot]["output_hash"], "Wrong assigned job")
            request = request_for(manifest, cases[index], run, slot)
            expected[key] = {"request_sha": digest(encoded(request)), "prompt_sha": result["prompt"],
                             "note_sha": manifest["hashes"]["note"] if slot % 2 else None}
        doc = {"case": cases[index], "expected": expected}
        _, grades = compare(doc, {s: outputs[s] for s in slots}, encoded(report))
        ids = {report["verifier"], *(entry["worker"] for entry in members.values())}
        require(not ids.intersection(workers), "Worker reused across cases")
        workers.update(ids)
        accepted.update(grades)
    require(set(accepted) == set(outputs), "A saved answer has no verifier")
    for job in jobs:
        grade = accepted.get(str(job["slot"]))
        if grade and "error" not in grade:
            require(job["state"] == "complete" and encoded(json.loads(job["grade"])) == encoded(grade),
                    "Saved grade changed")
        else:
            require(job["state"] in ("failed", "canceled") and job["grade"] is None
                    and (not grade or job["error"] == grade["error"]), "Incomplete result changed")
    require(encoded(remote) == receipt(manifest, run, remote["checks"], accepted, remote["operations"]),
            "Verification manifest changed")
