"""A separate, read-only machine checks published source cells and submitted fields."""
import hashlib
import json
from pathlib import Path


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(items):
    if len(items) != len(dict(items)):
        raise ValueError("Repeated field")
    return dict(items)


def check(case, raw):
    rows = {r["id"]: r["cells"]["today"] for r in case["rows"]}
    if len(rows) != len(case["rows"]) or not all(type(n) is int for n in rows.values()):
        raise ValueError("Ambiguous source")
    expected = {}
    for group in ("BUS", "IND"):
        key = group + "_EFT"
        if rows["V_" + key] != rows["II_" + key]:
            raise ValueError("Inconsistent EFT rows")
        for name in ("V_" + key, "II_" + key, "V_" + group + "_CHECK"):
            expected[name] = rows[name]
    eft = rows["V_BUS_EFT"] + rows["V_IND_EFT"]
    checks = rows["V_BUS_CHECK"] + rows["V_IND_CHECK"]
    reference = {"eft": eft, "checks": checks, "issued": eft + checks}
    answer = json.loads(raw, object_pairs_hook=unique)
    if (type(answer) is not dict or set(answer) != {"numbers", "evidence"}
            or type(answer["numbers"]) is not dict or type(answer["evidence"]) is not list):
        raise ValueError("Missing structured answer")
    numbers = answer["numbers"]
    numeric = numbers == reference and all(type(n) is int for n in numbers.values())
    unused = expected.copy()
    reasons = []
    for cell in answer["evidence"]:
        if type(cell) is not dict or set(cell) != {"row", "column", "value"} or type(cell["row"]) is not str:
            reasons.append("Malformed citation")
        elif cell["column"] != "today":
            reasons.append("Wrong period")
        elif cell["row"] not in expected:
            reasons.append("Unsupported row")
        elif cell["row"] not in unused:
            reasons.append("Duplicate row")
        elif type(cell["value"]) is not int or cell["value"] != unused[cell["row"]]:
            reasons.append("Wrong cell value")
        else:
            del unused[cell["row"]]
    if unused:
        reasons.append("Missing daily cells")
    return {"reference": reference, "numbers_ok": numeric, "evidence_ok": not reasons,
            "citation_issues": sorted(set(reasons)), "correct_cells": len(expected) - len(unused),
            "passed": numeric and not reasons}


def identifier(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def verify(case, raw, expected):
    proof = json.loads(raw, object_pairs_hook=unique)
    fields = {"request_sha", "note_sha", "prompt_sha", "worker", "raw", "start_ns", "end_ns", "model_calls", "error"}
    if (type(proof) is not dict or set(proof) != fields or not identifier(proof["worker"])
            or type(proof["start_ns"]) is not int or type(proof["end_ns"]) is not int
            or not 0 < proof["start_ns"] < proof["end_ns"]
            or type(proof["model_calls"]) is not int or proof["model_calls"] != 1
            or not isinstance(proof["raw"], str) or len(proof["raw"]) > 12288
            or proof["error"] not in (None, "Generation failed or exceeded the output limit", "Generation timed out")
            or any(proof[k] != expected[k] for k in ("request_sha", "prompt_sha", "note_sha"))):
        raise ValueError("Output does not match the assigned job")
    result = {"sha256": sha(raw), "worker": proof["worker"], "request": proof["request_sha"],
              "note": proof["note_sha"], "prompt": proof["prompt_sha"],
              "start_ns": proof["start_ns"], "end_ns": proof["end_ns"]}
    try:
        grade = check(case, proof["raw"]) if proof["error"] is None else None
    except (ValueError, RecursionError):
        grade = None
    return {**result, "grade": grade}


def batch(doc, outputs, verifier):
    if not identifier(verifier) or not outputs or set(outputs) != set(doc["expected"]):
        raise ValueError("Missing or unexpected saved answer")
    entries = {slot: verify(doc["case"], data, doc["expected"][slot]) for slot, data in outputs.items()}
    if len({verifier, *(entry["worker"] for entry in entries.values())}) != len(entries) + 1:
        raise ValueError("Use a fresh machine for each worker and for verification")
    return {"verifier": verifier, "entries": entries}


def main():
    root = Path("/mnt/archil")
    doc = json.loads((root / "input/checks.json").read_bytes(), object_pairs_hook=unique)
    outputs = {}
    for slot in range(4):
        file = root / ("slot" + str(slot)) / "answer.json"
        if file.is_file():
            with file.open("rb") as stream:
                outputs[str(slot)] = stream.read(65537)
            if len(outputs[str(slot)]) > 65536:
                raise ValueError("Oversized output")
    verifier = sha(Path("/proc/sys/kernel/random/boot_id").read_bytes())
    print(json.dumps(batch(doc, outputs, verifier), sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
