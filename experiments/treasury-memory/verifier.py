"""Read-only independent scorer; missing workers stay in the denominator."""

import hashlib
import json
from pathlib import Path
import sys


def score(gold, results):
    expected = {arm + "/" + c for arm in ("base", "book") for c in gold["cases"]}
    if set(results) - expected:
        raise ValueError("Unknown output")
    scores = {}
    digest = hashlib.sha256()
    boots = set()
    for case, truth in sorted(gold["cases"].items()):
        scores[case] = {}
        for arm in ("base", "book"):
            key = arm + "/" + case
            row = results.get(key, {})
            if row:
                if (
                    row["input_sha256"] != truth["input_sha256"]
                    or row["model_sha256"] != gold["model_sha256"]
                    or row["book_sha256"]
                    != (gold["book_sha256"] if arm == "book" else None)
                ):
                    raise ValueError("Artifact identity " + key)
                if row["boot_id"] in boots:
                    raise ValueError("Reused worker")
                boots.add(row["boot_id"])
                digest.update(json.dumps([key, row], sort_keys=True).encode())
            value = row.get("answer_millions")
            scores[case][arm] = (
                value is not None and abs(value - truth["amount"]) <= gold["tolerance"]
            )
    return {
        "correct": {
            arm: sum(pair[arm] for pair in scores.values()) for arm in ("base", "book")
        },
        "pairs": scores,
        "observed": len(boots),
        "expected": len(expected),
        "sha256": digest.hexdigest(),
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        gold, results = [json.loads(Path(p).read_text()) for p in sys.argv[1:]]
    else:
        gold = json.loads(Path("/mnt/archil/grade/gold.json").read_text())
        root = Path("/mnt/archil/attempt")
        results = {
            "/".join(p.relative_to(root).parts[:2]): json.loads(p.read_text())
            for p in root.glob("*/*/answer.json")
        }
    print(json.dumps(score(gold, results), sort_keys=True))
