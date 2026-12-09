"""Rank the same judged ESCI products with two or more lexical rankers."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import gzip
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import time

GAINS = {"E": 1.0, "S": 0.1, "C": 0.01, "I": 0.0}
CUTOFF = 10
K1 = 1.2
B = 0.75
FIELDS = {
    "baseline": ("title",),
    "brand": ("title", "brand"),
    "color": ("title", "color"),
    "attributes": ("title", "brand", "color"),
}
WORD = re.compile(r"[^\W_]+", re.UNICODE)
DISCOUNTS = tuple(math.log2(rank + 1) for rank in range(1, CUTOFF + 1))


def tokens(text):
    return WORD.findall(text.casefold())


def document(product, variant):
    return tokens(" ".join(product[field] for field in FIELDS[variant]))


def json_line(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_input(path, expected_digest):
    data = path.read_bytes()
    if digest(data) != expected_digest:
        raise ValueError(f"input digest mismatch: {path.name}")
    return gzip.decompress(data)


def load_inputs(root, split):
    manifest = json.loads((root / "manifest.json").read_text())
    filenames = manifest["files"]
    name = f"{split}.jsonl.gz"
    queries = [json.loads(line) for line in read_input(root / name, filenames[name]).splitlines()]
    stats = json.loads(read_input(root / "stats.json.gz", filenames["stats.json.gz"]))
    return manifest, queries, stats


def rank(query_terms, products, variant, stats):
    doc_count, average_length, document_frequencies = stats
    scored = []
    for product in products:
        words = document(product, variant)
        term_frequencies = Counter(words)
        length_normalization = K1 * (1 - B + B * len(words) / average_length)
        score = 0.0
        for term in query_terms:
            frequency = term_frequencies[term]
            if frequency:
                hits = document_frequencies.get(term, 0)
                idf = math.log1p((doc_count - hits + 0.5) / (hits + 0.5))
                score += idf * frequency * (K1 + 1) / (frequency + length_normalization)
        scored.append((-round(score, 10), product["product_id"], product))
    return [row[2] for row in sorted(scored)[:CUTOFF]]


def dcg(gains):
    return math.fsum(gain / discount for gain, discount in zip(gains, DISCOUNTS))


def score_rows(query, variants, stats, run_id):
    products = query["products"]
    query_terms = sorted(set(tokens(query["query"])))
    ideal = dcg(sorted((GAINS[item["label"]] for item in products), reverse=True))
    rankings = {}
    for variant in variants:
        top = rank(query_terms, products, variant, stats[variant])
        rankings[variant] = {
            "ndcg_at_10": round(dcg(GAINS[p["label"]] for p in top) / ideal, 12),
            "top": [
                {"rank": rank_number, **p}
                for rank_number, p in enumerate(top, 1)
            ],
        }
    return {
        "run_id": run_id,
        "query_id": query["query_id"],
        "query": query["query"],
        "locale": query["locale"],
        "candidate_count": len(products),
        "rankings": rankings,
    }


def partition(size, count, index):
    return range(index * size // count, (index + 1) * size // count)


def batch_file(root, index):
    return root / f"batch-{index:04}.jsonl"


def write_atomic(path, data):
    temporary = path.with_suffix(path.suffix + ".partial")
    with temporary.open("wb") as file:
        file.write(data)
    temporary.replace(path)


def run_worker(input_dir, output, args, worker_index):
    started = time.time_ns()
    _, queries, stats = load_inputs(input_dir, args.split)
    indices = (
        [args.batch_index] if args.batch_index is not None
        else partition(args.batches, args.workers, worker_index)
    )
    timings = {}
    for index in indices:
        rows = []
        for query_index in partition(len(queries), args.batches, index):
            before = time.perf_counter_ns()
            rows.append(score_rows(queries[query_index], args.variants, stats, args.run_id))
            timings[str(queries[query_index]["query_id"])] = time.perf_counter_ns() - before
        write_atomic(batch_file(output, index), "".join(map(json_line, rows)).encode())
    interval = {
        "start_ns": started,
        "end_ns": time.time_ns(),
        "batch_indices": list(indices),
        "query_ns": timings,
        "machine": platform.machine(),
        "system": platform.system(),
        "python": platform.python_version(),
    }
    worker_id = f"batch-{args.batch_index}" if args.batch_index is not None else worker_index
    write_atomic(output / f"worker-{worker_id}.json", json_line(interval).encode())


def validate_row(row, expected, args):
    for field in ("query_id", "locale", "query"):
        if row[field] != expected[field]:
            raise ValueError(f"query identity mismatch: {expected['query_id']}")
    candidates = {item["product_id"]: item for item in expected["products"]}
    if row["run_id"] != args.run_id or row["candidate_count"] != len(candidates):
        raise ValueError(f"run or candidate count mismatch: {row['query_id']}")
    if set(row["rankings"]) != set(args.variants):
        raise ValueError(f"ranker coverage mismatch: {row['query_id']}")
    oracle_gains = [GAINS[item["label"]] for item in candidates.values()]
    ideal = dcg(sorted(oracle_gains, reverse=True))
    for ranking in row["rankings"].values():
        top = ranking["top"]
        ids = [item["product_id"] for item in top]
        if len(ids) != min(CUTOFF, len(candidates)) or len(set(ids)) != len(ids):
            raise ValueError(f"ranking size or duplicate product: {row['query_id']}")
        for rank_number, item in enumerate(top, 1):
            if item != {"rank": rank_number, **candidates[item["product_id"]]}:
                raise ValueError(f"product or rank mismatch: {row['query_id']}")
        score = round(dcg(GAINS[item["label"]] for item in top) / ideal, 12)
        if ranking["ndcg_at_10"] != score:
            raise ValueError(f"score mismatch: {row['query_id']}")


def peak_workers(intervals):
    edges = sorted(
        (t, change) for item in intervals for t, change in
        ((item["start_ns"], 1), (item["end_ns"], -1))
    )
    active = maximum = 0
    for _, change in edges:
        active += change
        maximum = max(active, maximum)
    return maximum


def verify(input_dir, output, args, manifest, queries):
    if (output / "summary.json").exists():
        raise ValueError("verified output already exists; use a new attempt directory")
    rows = []
    for index in range(args.batches):
        path = batch_file(output, index)
        if not path.is_file():
            raise ValueError(f"missing batch {index}")
        keys = partition(len(queries), args.batches, index)
        try:
            batch = list(map(json.loads, path.read_text().splitlines()))
        except ValueError as error:
            raise ValueError(f"malformed batch {index}") from error
        if len(batch) != len(keys):
            raise ValueError(f"batch {index} expected {len(keys)} queries, found {len(batch)}")
        for row, query_index in zip(batch, keys):
            validate_row(row, queries[query_index], args)
        rows.extend(batch)
    intervals = [json.loads(p.read_text()) for p in sorted(output.glob("worker-*.json"))]
    covered_batches = sorted(index for item in intervals for index in item["batch_indices"])
    if covered_batches != list(range(args.batches)):
        raise ValueError("worker intervals do not cover each batch once")
    for item in intervals:
        expected_ids = {
            str(queries[query_index]["query_id"])
            for index in item["batch_indices"]
            for query_index in partition(len(queries), args.batches, index)
        }
        if item["start_ns"] >= item["end_ns"] or set(item["query_ns"]) != expected_ids:
            raise ValueError("invalid worker interval or query timing IDs")
        if any(type(value) is not int or value <= 0 for value in item["query_ns"].values()):
            raise ValueError("query timings must be positive integer nanoseconds")
    query_times = sorted(value for item in intervals for value in item["query_ns"].values())
    query_rows = "".join(map(json_line, rows)).encode()
    pair_count = sum(row["candidate_count"] for row in rows)
    ndcg = {
        variant: math.fsum(row["rankings"][variant]["ndcg_at_10"] for row in rows) / len(rows)
        for variant in args.variants
    }
    summary = {
        "run_id": args.run_id,
        "split": args.split,
        "input_manifest_sha256": digest((input_dir / "manifest.json").read_bytes()),
        "input_sha256": {name: manifest["files"][name] for name in (f"{args.split}.jsonl.gz", "stats.json.gz")},
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "queries_expected": len(queries),
        "queries_scored": len(rows),
        "candidates_expected": sum(len(query["products"]) for query in queries),
        "candidates_scored": pair_count,
        "batches_expected": args.batches,
        "batches_verified": len(covered_batches),
        "workers": len(intervals),
        "peak_workers": peak_workers(intervals),
        "worker_wall_ns": max(item["end_ns"] for item in intervals) - min(item["start_ns"] for item in intervals),
        "environments": sorted({f'{item["system"]} {item["machine"]} Python {item["python"]}' for item in intervals}),
        "joint_rank_query_p50_ms": query_times[len(query_times) // 2] / 1e6,
        "joint_rank_query_p95_ms": query_times[math.ceil(0.95 * len(query_times)) - 1] / 1e6,
        "mean_ndcg_at_10": ndcg,
        "rows_sha256": digest(query_rows),
        "rows_bytes": len(query_rows),
    }
    write_atomic(output / "queries.jsonl", query_rows)
    write_atomic(output / "summary.json", json_line(summary).encode())
    print(json_line(summary), end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split", choices=("train", "test"), required=True)
    parser.add_argument("--variants", type=lambda text: text.split(","), required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--batches", type=int, required=True)
    parser.add_argument("--workers", type=int, default=1)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--worker-index", type=int)
    group.add_argument("--batch-index", type=int)
    args = parser.parse_args()
    if len(set(args.variants)) != len(args.variants) or set(args.variants) - FIELDS.keys():
        parser.error("variants must be unique names from " + ", ".join(FIELDS))
    if not 1 <= args.workers <= args.batches:
        parser.error("expected 1 <= workers <= batches")
    if args.worker_index is not None and not 0 <= args.worker_index < args.workers:
        parser.error("worker index out of range")
    if args.batch_index is not None and not 0 <= args.batch_index < args.batches:
        parser.error("batch index out of range")
    manifest = json.loads((args.input_dir / "manifest.json").read_text())
    if args.batches > manifest["counts"][args.split]["queries"]:
        parser.error("every batch must contain at least one query")
    if args.mode == "verify":
        if args.worker_index is not None or args.batch_index is not None:
            parser.error("verify requires all workers and batches")
        manifest, queries, _ = load_inputs(args.input_dir, args.split)
        verify(args.input_dir, args.output, args, manifest, queries)
        return
    args.output.mkdir(parents=True, exist_ok=True)
    if (args.output / "summary.json").exists():
        parser.error("verified output already exists; use a new attempt directory")
    job = partial(run_worker, args.input_dir, args.output, args)
    if args.worker_index is not None or args.batch_index is not None or args.workers == 1:
        job(args.worker_index if args.worker_index is not None else 0)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(job, range(args.workers)))


if __name__ == "__main__":
    main()
