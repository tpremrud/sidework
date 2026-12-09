import argparse
from collections import Counter
from decimal import Decimal, localcontext
import gzip
import hashlib
from itertools import zip_longest
import json
from pathlib import Path

source = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description="Compare fresh multilingual results with local and cloud results.")
parser.add_argument("fresh_dir", type=Path)
parser.add_argument("--data", type=Path, default=source / "data")
parser.add_argument("--local", type=Path, default=source / "runs/local-100")
parser.add_argument("--cloud", type=Path, default=source / "runs/archil-100")
parser.add_argument("--us-rows", type=Path, help="Canonical queries.jsonl or gzip output from the US run",
                    default=source.parent / "evidence/esci-us-heldout-20261208.jsonl.gz")
args = parser.parse_args()
fresh_dir, local_dir, cloud_dir = args.fresh_dir, args.local, args.cloud
published = {"us": (8956, 181701), "es": (2417, 65883), "jp": (3123, 88789)}


def load(path):
    return json.loads(path.read_bytes())


def digest(path, open_file=open):
    with open_file(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


receipt = load(cloud_dir / "receipt.json")
cloud, local, fresh = [load(path / "summary.json") for path in (cloud_dir, local_dir, fresh_dir)]
canonical_sha = digest(fresh_dir / "queries.jsonl")
assert digest(local_dir / "queries.jsonl") == canonical_sha
assert receipt["accepted"] and receipt["mode"] == "live"
assert receipt["execs_completed"] == receipt["execs_attempted"] == 5
assert receipt["local_rows_sha256"] == receipt["remote_rows_sha256"] == canonical_sha
for key in ("rows_sha256", "runner_sha256", "input_sha256", "reports", "batches_verified", "peak_workers"):
    assert cloud[key] == local[key] == fresh[key]
assert fresh["rows_sha256"] == canonical_sha and fresh["batches_verified"] == 100 and fresh["peak_workers"] == 4

counts, pairs = Counter(), Counter()
seen = set()
wins = {}
projection = hashlib.sha256()
with gzip.open(args.data / "test.jsonl.gz", "rt") as input_file, (fresh_dir / "queries.jsonl").open() as output_file:
    for input_line, output_line in zip_longest(input_file, output_file):
        query, row = json.loads(input_line), json.loads(output_line)
        locale = query["locale"]
        key = locale, query["query_id"]
        assert key == (row["locale"], row["query_id"]) and key not in seen
        assert query["query"] == row["query"] and len(query["products"]) == row["candidate_count"]
        seen.add(key)
        counts[locale] += 1
        pairs[locale] += row["candidate_count"]
        if locale == "us":
            del row["rankings"]["selected"]
            row["run_id"] = "esci-us-heldout-20261208"
            projection.update((json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
        else:
            ranks = row["rankings"]
            delta = ranks["selected"]["ndcg_at_10"] - ranks["attributes"]["ndcg_at_10"]
            if locale not in wins or delta > wins[locale][0]:
                wins[locale] = delta, query, row

assert {locale: (counts[locale], pairs[locale]) for locale in counts} == published
root = source.parent / "evidence"
us_digest = projection.hexdigest()
original_receipt = load(root / "scale-1000/receipt.json")
assert original_receipt["accepted"]
assert us_digest == digest(args.us_rows, gzip.open if args.us_rows.suffix == ".gz" else open) == original_receipt["remote_rows_sha256"]
assert us_digest == cloud["us_legacy_rows_sha256"] == local["us_legacy_rows_sha256"] == fresh["us_legacy_rows_sha256"]

gains = dict(zip("ESCI", map(Decimal, ("1.0", ".1", ".01", "0"))))
with localcontext() as context:
    context.prec = 45
    discounts = [Decimal(2).ln() / Decimal(rank + 1).ln() for rank in range(1, 11)]
    for locale, (_, query, row) in sorted(wins.items()):
        labels = {p["product_id"]: p["label"] for p in query["products"]}
        ideal = sum(g * discount for g, discount in zip(sorted((gains[x] for x in labels.values()), reverse=True), discounts))
        scores = {}
        for variant, payload in row["rankings"].items():
            codes = [labels[p["product_id"]] for p in payload["top"]]
            assert codes == [p["label"] for p in payload["top"]]
            actual = sum(gains[code] * discount for code, discount in zip(codes, discounts)) / ideal
            assert abs(actual - Decimal(str(payload["ndcg_at_10"]))) <= Decimal("5e-13")
            scores[variant] = {"ndcg": str(actual.quantize(Decimal("1e-12"))), "labels": codes}
        print(json.dumps({"locale": locale, "query": query["query"], "id": query["query_id"],
                          "candidates": len(labels), "ideal": str(ideal), "oracle": scores}, ensure_ascii=False))
print(json.dumps({"status": "PASS", "coverage": published, "rows_sha256": canonical_sha,
                  "recomputed_us_sha256": us_digest, "archil_attempt": receipt["attempt"]}))
