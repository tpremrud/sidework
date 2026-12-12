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
    names = set(calls) | {"confirm-receipt"}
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
