"""Build paired public Treasury requests and score returned text entirely offline."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "runtime"
CATALOG = ROOT / "examples/experiments"
HASHES = {
    "examples/experiments/refunds-luna.yaml": "a893fcb2b09d17dd4ce7b00f838bd21f189bbc995b76371cafc805ba81658062",
    "examples/experiments/treasury/analyst-v1.md": "0de717df7795f1b2534068e95025d6182ef09da23e12570ea43294a1973ce22b",
    "examples/experiments/treasury/2024-06-12.json": "e822a7250d6333ee7b3eb36161283089da1c42c8016959d2a1ad045338920b73",
    "examples/experiments/treasury/2025-04-16.json": "ea56bd15e2fe90177ebb7a3b69f7e775e8987c7d2b65fed100f31cd5b7bee8a0",
    "runtime/experiment_producer.py": "01a60d2752d8e6a792c71bdaeb54f7fcb552e8cb88d1a773a5747316337a25fa",
    "runtime/experiment_verifier.py": "b13794835bcd307843ce6667e23fb7c84dec7ac875b5953c20ee1d6727272c8b",
}
DATES = ("2024-06-12", "2025-04-16")
ARMS = ("documents", "fixed-note")
# Independently transcribed from the two original PDF statements.
SOURCE_TOTALS = {"2024-06-12": (1290, 66, 1356), "2025-04-16": (9108, 168, 9276)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verified_modules():
    for name, expected in HASHES.items():
        if digest((ROOT / name).read_bytes()) != expected:
            raise ValueError("Frozen input changed: " + name)
    sys.path.insert(0, str(RUNTIME))
    from experiment_producer import task_text
    from experiment_verifier import check

    return task_text, check


def reject_constant(token):
    raise ValueError("Non-JSON numeric constant: " + token)


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON member")
    return value


def packet(date):
    return json.loads((CATALOG / "treasury" / (date + ".json")).read_bytes())


def requests(date):
    return render_pair(packet(date))


def render_pair(case):
    date = case["case_id"]
    render, _ = verified_modules()
    # The pinned YAML uses a literal block with default final-newline chomping.
    yaml = (CATALOG / "refunds-luna.yaml").read_text()
    block = yaml.split("prompt: |\n", 1)[1].split("\nmodel:", 1)[0]
    if not all(line.startswith("  ") for line in block.splitlines()):
        raise ValueError("Unexpected template indentation")
    template = "\n".join(line[2:] for line in block.splitlines()) + "\n"
    note = (CATALOG / "treasury/analyst-v1.md").read_text()
    result = []
    for arm in ARMS:
        task = render(
            {"case": case, "prompt": template}, note if arm == "fixed-note" else ""
        )
        if len(task.encode()) > 16384:
            raise ValueError("Oversized task")
        result.append(
            {"id": f"refund-{date}-{arm}", "input": task, "max_output_tokens": 8192}
        )
    return result


def lines(records):
    return "".join(
        json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in records
    ).encode()


def score(expected, data, grade):
    """An ambiguous exchange fails as a batch. An omitted attempt stays missing."""
    observed = {}
    for line in data.splitlines():
        record = json.loads(
            line, object_pairs_hook=unique, parse_constant=reject_constant
        )
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ValueError("Invalid result envelope")
        key = record["id"]
        if key not in expected or key in observed:
            raise ValueError("Unknown or duplicate result ID")
        if (
            not isinstance(record.get("status"), str)
            or not record["status"]
            or not isinstance(record.get("text"), str)
        ):
            raise ValueError("Invalid status or text")
        observed[key] = record
    entries = []
    for key in expected:
        record = observed.get(key)
        row = {
            "id": key,
            "status": record["status"] if record else "missing",
            "grade": None,
        }
        if record:
            try:
                row["text_sha256"] = digest(record["text"].encode())
            except UnicodeEncodeError:
                row["text_encoding_error"] = True
                if record["status"] == "completed":
                    row["outcome"] = "invalid"
                entries.append(row)
                continue
        if record and record["status"] == "completed":
            try:
                # A renderer can truncate text. Never repair incomplete or malformed JSON.
                if len(record["text"].encode()) > 131072:
                    raise ValueError("Oversized response")
                row["grade"] = grade(key, record["text"])
                row["outcome"] = "pass" if row["grade"]["passed"] else "wrong"
            except (ValueError, RecursionError):
                row["outcome"] = "invalid"
        entries.append(row)
    completed = sum(r["status"] == "completed" for r in entries)
    valid = sum(r["grade"] is not None for r in entries)
    passes = sum(r.get("outcome") == "pass" for r in entries)
    return {
        "expected": len(expected),
        "completed": completed,
        "passes": passes,
        "graded": valid,
        "complete": valid == len(expected),
        "results_sha256": digest(data),
        "entries": entries,
    }


def grade_refund(date, raw):
    return grade_refund_case(packet(date), SOURCE_TOTALS[date], raw)


def grade_refund_case(case, totals, raw):
    _, check = verified_modules()
    alias = json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant)
    grade = check(case, raw)
    if tuple(grade["reference"][k] for k in ("eft", "checks", "issued")) != totals:
        raise RuntimeError("Independent reference disagrees with source-derived key")
    # Pre-results sensitivity check for the specific row_id alias found in seeded review.
    # Keep every original verdict. Never discard extra keys or coerce amounts or periods.
    changed = 0
    for cell in alias["evidence"]:
        if isinstance(cell, dict) and set(cell) == {"row_id", "column", "value"}:
            cell["row"] = cell.pop("row_id")
            changed += 1
    if changed:
        alternate = check(case, json.dumps(alias))
        grade["format_diagnostic"] = {
            "row_id_alias_count": changed,
            "numbers_ok": alternate["numbers_ok"],
            "evidence_ok": alternate["evidence_ok"],
            "passed": alternate["passed"],
        }
    return grade


def paired_outcome(report):
    if not report["complete"]:
        return "incomplete"
    documents, note = (row["grade"]["passed"] for row in report["entries"])
    if documents and note:
        return "both pass"
    if documents or note:
        return "documents only" if documents else "note only"
    return "neither passes"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["build", "score"])
    cli.add_argument("date", choices=DATES)
    cli.add_argument("frozen", type=Path)
    cli.add_argument("returned", type=Path, nargs="?")
    args = cli.parse_args()
    expected = requests(args.date)
    raw = lines(expected)
    if args.action == "build":
        with args.frozen.open("xb") as dest:
            dest.write(raw)
        print(digest(raw))
        return
    if args.frozen.read_bytes() != raw or args.returned is None:
        raise ValueError("Supply the exact frozen request file and the returned JSONL")
    report = score(
        [r["id"] for r in expected],
        args.returned.read_bytes(),
        lambda key, raw: grade_refund(args.date, raw),
    )
    report["pair_outcome"] = paired_outcome(report)
    report["requests_sha256"] = digest(raw)
    report["scorer_sha256"] = digest(Path(__file__).read_bytes())
    report["grader_sha256"] = HASHES["runtime/experiment_verifier.py"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
