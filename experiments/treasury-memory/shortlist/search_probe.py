"""Recompute a small reference result from public Parquet and check the Wayfair joins."""

from collections import Counter
from pathlib import Path
import csv
import gzip
import hashlib
import json
import math
import re
import sys

import pyarrow.parquet as pq

WANDS = Path(sys.argv[3])
SOURCE = Path(sys.argv[1])
SIDEWORK = Path(sys.argv[2])
ESCI_QIDS = (38381, 91984)
PAPER = {"E": 1, "S": 0.1, "C": 0.01, "I": 0}
SCRIPT = {"E": 1, "S": 0.01, "C": 0.1, "I": 0}
WORDS = re.compile(r"[^\W_]+")


def tokens(s):
    return WORDS.findall(s.casefold())


def ndcg(observed, truth, gains, limit):
    def dcg(items):
        return math.fsum(g / math.log2(r + 2) for r, g in enumerate(items[:limit]))

    return dcg([gains[s] for s in observed]) / dcg(
        sorted((gains[s] for s in truth), reverse=True)
    )


def bytesha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run_esci():
    example_fields = ["query_id", "query", "product_locale", "product_id", "esci_label"]
    examples = pq.read_table(
        SOURCE / "examples.parquet",
        columns=example_fields,
        filters=[
            ("product_locale", "=", "us"),
            ("query_id", "in", ESCI_QIDS),
            ("small_version", "=", 1),
            ("split", "=", "test"),
        ],
    ).to_pylist()
    ids = sorted({r["product_id"] for r in examples})
    products = pq.read_table(
        SOURCE / "products.parquet",
        columns=[
            "product_locale",
            "product_id",
            "product_title",
            "product_brand",
            "product_color",
        ],
        filters=[("product_locale", "=", "us"), ("product_id", "in", ids)],
    ).to_pylist()
    keys = {(p["product_locale"], p["product_id"]): p for p in products}
    assert len(products) == len(keys) == len(ids)
    archived = {
        r["query_id"]: r
        for r in map(
            json.loads, (SIDEWORK / "evidence/examples.jsonl").read_text().splitlines()
        )
    }
    with gzip.open(SIDEWORK / "data/stats.json.gz", "rt") as f:
        stats = json.load(f)
    result = []
    for qid in ESCI_QIDS:
        rows = [r for r in examples if r["query_id"] == qid]
        judgment = {r["product_id"]: r["esci_label"] for r in rows}
        assert len(judgment) == len(rows)
        query = rows[0]["query"]
        terms = sorted(set(tokens(query)))
        record = {
            "id": qid,
            "query": query,
            "joined_candidates": len(rows),
            "judgments": dict(Counter(judgment.values())),
            "models": {},
        }
        for model, fields in {
            "baseline": ["product_title"],
            "attributes": ["product_title", "product_brand", "product_color"],
        }.items():
            n, avg, df = stats[model]

            def order_key(row):
                p = keys[row["product_locale"], row["product_id"]]
                words = tokens(" ".join((p[f] or "") for f in fields))
                counts = Counter(words)
                k = 1.2 * (1 - 0.75 + 0.75 * len(words) / avg)
                bm25 = 0
                for t in terms:
                    if counts[t]:
                        hits = df.get(t, 0)
                        bm25 += (
                            math.log1p((n - hits + 0.5) / (hits + 0.5))
                            * counts[t]
                            * 2.2
                            / (counts[t] + k)
                        )
                return (-round(bm25, 10), p["product_id"])

            ordering = sorted(rows, key=order_key)
            pred = [r["esci_label"] for r in ordering]
            pids = [r["product_id"] for r in ordering]
            assert pids[:10] == [
                r["product_id"] for r in archived[qid]["rankings"][model]["top"]
            ]
            paper_10 = ndcg(pred, pred, PAPER, 10)
            assert (
                abs(paper_10 - archived[qid]["rankings"][model]["ndcg_at_10"]) < 1e-12
            )
            record["models"][model] = {
                "paper_gains_at_10": paper_10,
                "paper_gains_full": ndcg(pred, pred, PAPER, len(pred)),
                "publisher_script_composed_gains_full": ndcg(
                    pred, pred, SCRIPT, len(pred)
                ),
                "top_1": pids[0],
                "top_1_label": pred[0],
                "ordered_ids": pids,
            }
        result.append(record)
    return {
        "source_sha256": {
            name: bytesha(SOURCE / name)
            for name in ("examples.parquet", "products.parquet")
        },
        "cases": result,
    }


def run_wands():
    def read(name):
        with (WANDS / (name + ".csv")).open(newline="") as f:
            return list(csv.DictReader(f, delimiter="\t"))

    queries, products, labels = (read(s) for s in ("query", "product", "label"))
    q = {r["query_id"]: r for r in queries}
    p = {r["product_id"]: r for r in products}
    assert len(q) == len(queries) and len(p) == len(products)
    missing = sum(r["query_id"] not in q or r["product_id"] not in p for r in labels)
    counts = Counter((r["query_id"], r["product_id"]) for r in labels)
    pair_labels = {}
    for row in labels:
        pair_labels.setdefault((row["query_id"], row["product_id"]), set()).add(
            row["label"]
        )
    qid = "0"
    words = set(tokens(q[qid]["query"]))
    judged = [
        {"product_id": pid, "label": next(iter(values))}
        for (key, pid), values in pair_labels.items()
        if key == qid and len(values) == 1
    ]

    def key(r):
        product = p[r["product_id"]]
        return -len(words & set(tokens(product["product_name"]))), int(r["product_id"])

    ranked = sorted(judged, key=key)
    return {
        "sha256": {
            s: bytesha(WANDS / (s + ".csv"))
            for s in ("query", "product", "label")
        },
        "queries": len(q),
        "distinct_normalized_query_text": len(
            {" ".join(r["query"].casefold().split()) for r in queries}
        ),
        "products": len(p),
        "annotations": len(labels),
        "distinct_pairs": len(counts),
        "missing_foreign_keys": missing,
        "repeated_keys": sum(n > 1 for n in counts.values()),
        "conflicting_keys": sum(len(v) > 1 for v in pair_labels.values()),
        "conflict_example": {
            "query_id": "0",
            "product_id": "31306",
            "labels": sorted(pair_labels["0", "31306"]),
        },
        "label_counts": dict(Counter(r["label"] for r in labels)),
        "illustration": {
            "query_id": qid,
            "query": q[qid]["query"],
            "judged_candidates": len(judged),
            "top_id": ranked[0]["product_id"],
            "top_name": p[ranked[0]["product_id"]]["product_name"],
            "top_label": ranked[0]["label"],
            "precision_at_1_exact": int(ranked[0]["label"] == "Exact"),
            "exact_in_top_ten": sum(r["label"] == "Exact" for r in ranked[:10]),
        },
    }


print(json.dumps({"esci": run_esci(), "wands": run_wands()}, indent=2))
