"""Score and verify a frozen, locale-qualified ESCI Task 1 held-out run."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import math
from pathlib import Path
import platform
import time

import ranking
from ranking import legacy

VARIANTS = ("baseline", "attributes", "selected")
PUBLIC_COUNTS = {"us": (8956, 181701), "es": (2417, 65883), "jp": (3123, 88789)}


def load(data):
    manifest = json.loads((data / "test-manifest.json").read_bytes())
    recipe = json.loads((data / "recipe.json").read_bytes())
    if manifest["training_manifest_sha256"] != recipe["training_manifest_sha256"]:
        raise ValueError("train/test lineage mismatch")
    if legacy.digest(Path(legacy.__file__).read_bytes()) != recipe["legacy_benchmark_sha256"]:
        raise ValueError("legacy benchmark digest mismatch")
    for name in ("rank_benchmark.py", "ranking.py"):
        if legacy.digest(Path(__file__).with_name(name).read_bytes()) != recipe["freeze_code_sha256"][name]:
            raise ValueError(f"frozen code mismatch: {name}")
    data_name = "test.jsonl.gz"
    hashes = dict(manifest["files"], **{"stats.json.gz": recipe["statistics_sha256"]})
    queries = [json.loads(line) for line in legacy.read_input(data / data_name, hashes[data_name]).splitlines()]
    stats = json.loads(legacy.read_input(data / "stats.json.gz", hashes["stats.json.gz"]))
    keys = [(query["locale"], query["query_id"]) for query in queries]
    if len(set(keys)) != len(keys) or keys != sorted(keys):
        raise ValueError("query keys must be unique and sorted by locale and query ID")
    return recipe, queries, stats, hashes


def scored_row(query, run_id, recipe, stats):
    old = legacy.score_rows(
        query, ("baseline", "attributes"), stats["legacy"][query["locale"]], run_id
    )
    chosen = ranking.rank(query, recipe["selected"], stats["selected"])
    old["rankings"]["selected"] = {
        "ndcg_at_10": ranking.normalized_gain(chosen, query["products"]),
        "top": [{"rank": position, **item} for position, item in enumerate(chosen, 1)],
    }
    return old


def run_worker(args, index):
    started = time.time_ns()
    recipe, queries, stats, _ = load(args.input_dir)
    indices = legacy.partition(args.batches, args.workers, index)
    times = {}
    for batch in indices:
        rows = []
        for position in legacy.partition(len(queries), args.batches, batch):
            query = queries[position]
            before = time.perf_counter_ns()
            rows.append(scored_row(query, args.run_id, recipe, stats))
            times[f'{query["locale"]}/{query["query_id"]}'] = time.perf_counter_ns() - before
        legacy.write_atomic(legacy.batch_file(args.output, batch), "".join(map(legacy.json_line, rows)).encode())
    interval = {
        "start_ns": started, "end_ns": time.time_ns(),
        "batch_indices": list(indices), "query_ns": times,
        "machine": platform.machine(), "system": platform.system(), "python": platform.python_version(),
    }
    legacy.write_atomic(args.output / f"worker-{index}.json", legacy.json_line(interval).encode())


def summarize(rows):
    count = len(rows)
    means = {
        variant: math.fsum(row["rankings"][variant]["ndcg_at_10"] for row in rows) / count
        for variant in VARIANTS
    }
    comparisons = {}
    for reference in VARIANTS[:-1]:
        deltas = [
            round(row["rankings"]["selected"]["ndcg_at_10"] - row["rankings"][reference]["ndcg_at_10"], 12)
            for row in rows
        ]
        comparisons[reference] = {
            "mean_delta": means["selected"] - means[reference],
            "wins": sum(delta > 0 for delta in deltas),
            "ties": sum(delta == 0 for delta in deltas),
            "losses": sum(delta < 0 for delta in deltas),
        }
    return {
        "queries": count, "judged_pairs": sum(row["candidate_count"] for row in rows),
        "mean_ndcg_at_10": means, "selected_vs": comparisons,
    }


def original_us_digest(rows, run_id):
    projection = (
        legacy.json_line({
            **row, "run_id": run_id,
            "rankings": {key: row["rankings"][key] for key in ("baseline", "attributes")},
        })
        for row in rows
    )
    return legacy.digest("".join(projection).encode())


def verify(args, recipe, queries, input_hashes):
    rows = []
    for batch in range(args.batches):
        batch_path = legacy.batch_file(args.output, batch)
        if not batch_path.is_file():
            raise ValueError(f"missing batch {batch}")
        expected = legacy.partition(len(queries), args.batches, batch)
        actual = list(map(json.loads, batch_path.read_text().splitlines()))
        if len(actual) != len(expected):
            raise ValueError(f"wrong batch size: {batch}")
        for row, position in zip(actual, expected):
            query = queries[position]
            if len({p["product_id"] for p in query["products"]}) != len(query["products"]):
                raise ValueError("duplicate locale-qualified candidate")
            legacy.validate_row(row, query, args)
        rows.extend(actual)
    intervals = [json.loads(path.read_text()) for path in sorted(args.output.glob("worker-*.json"))]
    if len(intervals) != args.workers:
        raise ValueError("wrong worker count")
    batches = sorted(index for item in intervals for index in item["batch_indices"])
    if batches != list(range(args.batches)):
        raise ValueError("worker intervals do not cover each batch once")
    for item in intervals:
        query_ids = {
            f'{queries[pos]["locale"]}/{queries[pos]["query_id"]}'
            for batch in item["batch_indices"]
            for pos in legacy.partition(len(queries), args.batches, batch)
        }
        if item["start_ns"] >= item["end_ns"] or set(item["query_ns"]) != query_ids:
            raise ValueError("invalid worker interval or locale-qualified timing IDs")
        if any(type(value) is not int or value <= 0 for value in item["query_ns"].values()):
            raise ValueError("invalid query times")

    by_locale = {locale: [row for row in rows if row["locale"] == locale] for locale in ranking.LOCALES}
    reports = {locale: summarize(items) for locale, items in by_locale.items()}
    for locale, report in reports.items():
        if (report["queries"], report["judged_pairs"]) != PUBLIC_COUNTS[locale]:
            raise ValueError(f"wrong published coverage: {locale}")
    aggregate = summarize(rows)
    if aggregate["queries"] != sum(count for count, _ in PUBLIC_COUNTS.values()):
        raise ValueError("unknown locale in query rows")
    aggregate["equal_locale_mean_ndcg_at_10"] = {
        variant: math.fsum(report["mean_ndcg_at_10"][variant] for report in reports.values()) / len(reports)
        for variant in VARIANTS
    }
    us_digest = original_us_digest(by_locale["us"], recipe["run_reference_us"])
    if us_digest != recipe["reference_us_rows_sha256"]:
        raise ValueError("US baseline and incumbent projection changed from original receipt")
    query_bytes = "".join(map(legacy.json_line, rows)).encode()
    query_times = sorted(ns for item in intervals for ns in item["query_ns"].values())
    result = {
        "run_id": args.run_id, "split": "test", "reports": reports, "aggregate": aggregate,
        "queries_expected": len(queries), "queries_scored": len(rows),
        "candidates_expected": sum(len(query["products"]) for query in queries),
        "candidates_scored": aggregate["judged_pairs"],
        "batches_expected": args.batches, "batches_verified": len(batches), "workers": len(intervals),
        "peak_workers": legacy.peak_workers(intervals),
        "rows_sha256": legacy.digest(query_bytes), "rows_bytes": len(query_bytes),
        "us_legacy_rows_sha256": us_digest,
        "runner_sha256": legacy.digest(Path(__file__).read_bytes()),
        "input_sha256": {
            **input_hashes,
            **{name: legacy.digest((args.input_dir / name).read_bytes()) for name in ("recipe.json", "test-manifest.json")},
        },
        "joint_rank_query_p95_ms": query_times[math.ceil(0.95 * len(query_times)) - 1] / 1e6,
        "worker_wall_ns": max(item["end_ns"] for item in intervals) - min(item["start_ns"] for item in intervals),
        "environments": sorted({f'{item["system"]} {item["machine"]} Python {item["python"]}' for item in intervals}),
    }
    legacy.write_atomic(args.output / "queries.jsonl", query_bytes)
    legacy.write_atomic(args.output / "summary.json", legacy.json_line(result).encode())
    print(legacy.json_line(result), end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split", choices=("test",), required=True)
    parser.add_argument("--batches", type=int, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--worker-index", type=int)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    args.variants = VARIANTS
    if not 1 <= args.workers <= args.batches <= 1000:
        parser.error("require 1 <= workers <= batches <= 1000")
    if args.worker_index is not None and (args.mode == "verify" or not 0 <= args.worker_index < args.workers):
        parser.error("worker index is valid only within the configured workers for run")
    if (args.output / "summary.json").exists():
        parser.error("verified output already exists")
    if args.mode == "verify":
        recipe, queries, _, hashes = load(args.input_dir)
        verify(args, recipe, queries, hashes)
        return
    args.output.mkdir(parents=True, exist_ok=True)
    job = partial(run_worker, args)
    if args.worker_index is not None:
        job(args.worker_index)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(job, range(args.workers)))


if __name__ == "__main__":
    main()
