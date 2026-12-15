"""Independently recount saved rankings, including new Exact-to-Irrelevant drops."""

import gzip
import json
import math
from pathlib import Path
import sys


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate key")
    return dict(pairs)


def read(path):
    raw = Path(path).read_bytes()
    return json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw, object_pairs_hook=unique)


def score(order, labels):
    if (not labels or type(order) is not list or len(order) != min(len(labels), 10)
            or len(set(order)) != len(order) or not set(order) <= labels.keys()):
        raise ValueError("Invalid ranking")
    weights = {"E": 100, "S": 10, "C": 1, "I": 0}
    values = [weights[labels[item]] for item in order]
    best = sorted((weights[label] for label in labels.values()), reverse=True)[:10]
    discounts = [1 / math.log2(i + 2) for i in range(len(values))]
    return sum(x * d for x, d in zip(values, discounts)) / sum(x * d for x, d in zip(best, discounts))


def compare(labels, current, candidate):
    if not labels or labels.keys() != current.keys() or labels.keys() != candidate.keys():
        raise ValueError("Expected complete output for every reference")
    before, after, gains, losses, severe = [], [], [], [], []
    for key, judgments in labels.items():
        before.append(score(current[key], judgments))
        after.append(score(candidate[key], judgments))
        old = judgments[current[key][0]]
        new = judgments[candidate[key][0]]
        if old == "E" and new != "E":
            losses.append(key)
            if new == "I":
                severe.append(key)
        elif old != "E" and new == "E":
            gains.append(key)

    def exact(key, output):
        return labels[key][output[key][0]] == "E"

    checks = {key: exact(key, candidate) for key in ("q001", "q002", "q006")}
    checks["no_new_severe_drops"] = not severe
    checks["no_exact_decline"] = len(gains) >= len(losses)
    checks["no_ndcg_decline"] = math.fsum(after) >= math.fsum(before)
    return {
        "queries": len(labels), "pairs": sum(map(len, labels.values())),
        "current_exact": sum(exact(key, current) for key in labels),
        "candidate_exact": sum(exact(key, candidate) for key in labels),
        "current_ndcg": math.fsum(before) / len(before),
        "candidate_ndcg": math.fsum(after) / len(after),
        "gains": len(gains), "losses": len(losses), "severe": len(severe),
        "severe_ids": severe, "checks": checks, "hold": not all(checks.values()),
    }


if __name__ == "__main__":
    references, baseline, challenger = sys.argv[1:]
    print(json.dumps(compare(read(references), read(baseline), read(challenger)), indent=2))
