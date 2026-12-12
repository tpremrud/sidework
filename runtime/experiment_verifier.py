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


def verify(case, raw):
    proof = json.loads(raw, object_pairs_hook=unique)
    result = {"sha256": sha(raw), "worker": proof["worker"], "request": proof["request_sha"],
              "note": proof["note_sha"], "prompt": proof["prompt_sha"]}
    try:
        grade = check(case, proof["raw"]) if proof["error"] is None else None
    except (ValueError, RecursionError):
        grade = None
    return {**result, "grade": grade}


def main():
    root = Path("/mnt/archil")
    inputs = json.loads((root / "input/request.json").read_bytes())
    entries = {}
    for slot in range(4):
        file = root / ("slot" + str(slot)) / "answer.json"
        if file.is_file():
            entries[str(slot)] = verify(inputs["case"], file.read_bytes())
    print(json.dumps({"verifier": sha(Path("/proc/sys/kernel/random/boot_id").read_bytes()), "entries": entries},
                     sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
