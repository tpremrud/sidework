"""Summarize resolved blinded ratings and producer telemetry from the frozen schedules."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median

METRICS = ("numeric_pass", "evidence_pass", "explanation_pass", "full")


def read(path):
    return json.loads(path.read_bytes())


def counts(rows):
    return {
        "outputs": len(rows),
        **{metric: sum(int(row[metric]) for row in rows) for metric in METRICS},
        **{
            field: [
                sum(row[field + "_correct"] for row in rows),
                sum(row[field + "_total"] for row in rows),
            ]
            for field in ("numeric", "evidence", "explanation")
        },
        "material_contradictions": sum(row["material_contradiction"] for row in rows),
        "invalid_citations": sum(row["invalid_citation_count"] for row in rows),
    }


def records_by(rows, index):
    return {
        key: counts([row for row in rows if row["id"].split("-")[index] == key])
        for key in sorted({row["id"].split("-")[index] for row in rows})
    }


def matched(rows):
    by_case = {}
    for row in rows:
        case, arm = row["id"].rsplit("-", 1)
        by_case.setdefault(case, {})[arm] = row
    scores = {}
    for metric in METRICS:
        pairs = [
            (int(arms["B"][metric]), int(arms["A"][metric]))
            for arms in by_case.values()
        ]
        scores[metric] = {
            "B_only": pairs.count((1, 0)),
            "A_only": pairs.count((0, 1)),
            "both_pass": pairs.count((1, 1)),
            "neither": pairs.count((0, 0)),
        }
    return scores


def peak(intervals):
    events = sorted(
        (instant, step)
        for start, stop in intervals
        for instant, step in ((start, 1), (stop, -1))
    )
    active = highest = 0
    for _, step in events:
        active += step
        highest = max(active, highest)
    return highest


def telemetry(root):
    receipts = [read(p) for p in sorted((root / "receipts").glob("*.json"))]
    outputs = [read(p) for p in sorted((root / "answers").glob("*.json"))]
    spans = [(r["submitted_ns"], r["returned_ns"]) for r in receipts]
    running = [(r["start_ns"], r["end_ns"]) for r in outputs]

    def sum_timings(label, unit):
        values = [
            int(m.group(1))
            for r in outputs
            for line in r.get("timings", [])
            if label in line
            for m in [re.search(r"/\s*(\d+) " + unit, line)]
            if m
        ]
        return {"sum": sum(values), "traces": len(values)}

    actions = [a for r in outputs for a in r["arithmetic"]]
    return {
        "provider_receipts": len(receipts),
        "exports": len(outputs),
        "receipt_states": dict(Counter(r["state"] for r in receipts)),
        "worker_errors": sum(bool(r["error"]) for r in outputs),
        "distinct_boot_ids": len({r["boot_id"] for r in outputs}),
        "recorded_model_calls": sum(r["model_calls"] for r in outputs),
        "arithmetic_attempts": len(actions),
        "arithmetic_evaluated": sum("result" in a for a in actions),
        "arithmetic_rejected": sum("error" in a for a in actions),
        "prompt_tokens": sum_timings("prompt eval time", "tokens"),
        "sampling_steps": sum_timings("sample time", "runs"),
        "wall_seconds": round(
            (max(e for _, e in spans) - min(s for s, _ in spans)) / 1e9, 3
        ),
        "median_worker_seconds": round(median((e - s) / 1e9 for s, e in running), 3)
        if running
        else None,
        "peak_outstanding": peak(spans),
        "peak_worker_overlap": peak(running),
    }


def summarize(evidence, ratings):
    reviewed = read(ratings)
    if not reviewed["resolved"]:
        raise ValueError("Disputes require adjudication")
    real = [r for r in reviewed["scores"] if r["id"].startswith("dev")]
    diag = [r for r in reviewed["scores"] if r["id"].startswith("diag")]
    assert (len(real), len(diag)) == (40, 4)
    return {
        "real": counts(real),
        "by_arm": records_by(real, 2),
        "by_task": records_by(real, 1),
        "by_date": records_by(real, 0),
        "by_case": {
            k: counts([r for r in real if r["id"].rsplit("-", 1)[0] == k])
            for k in sorted({r["id"].rsplit("-", 1)[0] for r in real})
        },
        "B_vs_A": matched(real),
        "synthetic": counts(diag),
        "synthetic_by_arm": records_by(diag, 2),
        "reader_agreement": reviewed["reader_agreement"],
        "telemetry": {g: telemetry(evidence / g) for g in ("pilot", "diagnostic")},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("evidence", "ratings", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    args.output.write_text(
        json.dumps(summarize(args.evidence, args.ratings), indent=2) + "\n"
    )
