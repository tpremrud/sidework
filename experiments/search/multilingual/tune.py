"""Run one development-only Autoresearch iteration in a fresh process."""

import argparse
from collections import Counter
import gzip
import json
import math
from pathlib import Path
import subprocess
import time

import ranking
from ranking import legacy


def save_gzip(path, records):
    with path.open("xb") as stream, gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0) as archive:
        for record in records:
            archive.write(legacy.json_line(record).encode())


def read_training(data):
    manifest = json.loads((data / "train-manifest.json").read_bytes())
    data_name = "train.jsonl.gz"
    queries = [
        json.loads(line)
        for line in legacy.read_input(data / data_name, manifest["files"][data_name]).splitlines()
    ]
    counts = Counter(row["locale"] for row in queries)
    pairs = Counter()
    seen = set()
    for row in queries:
        key = row["locale"], row["query_id"]
        labels = {p["product_id"]: p["label"] for p in row["products"]}
        if key in seen or len(labels) != len(row["products"]) or set(labels.values()) - ranking.GAINS.keys():
            raise ValueError(f"duplicate identity or invalid judgment: {key}")
        pairs[row["locale"]] += len(labels)
        seen.add(key)
    for locale in ranking.LOCALES:
        count = manifest["counts"][locale]
        if counts[locale] != count["queries"] or pairs[locale] != count["pairs"]:
            raise ValueError(f"incomplete training input: {locale}")
    if sum(counts.values()) != 33804 or sum(pairs.values()) != 781638:
        raise ValueError("development counts do not match the standard ranking split")
    return queries, manifest


def evaluate(args):
    start = time.monotonic()
    ranking.check_tokenizers()
    queries, manifest = read_training(args.data)
    recipe = ranking.INITIAL
    if args.hypothesis != "initial":
        if args.incumbent is None:
            raise ValueError("incremental trials must name the current incumbent")
        recipe = ranking.candidate(json.loads(args.incumbent.read_bytes())["recipe"], args.hypothesis)
    stats = ranking.fit(queries, recipe, ("baseline", "attributes"))
    scores = {locale: [] for locale in ranking.LOCALES}
    rows = []
    for query in queries:
        locale = query["locale"]
        products = query["products"]
        top = ranking.rank(query, recipe, stats)
        ids = {p["product_id"] for p in top}
        if len(ids) != min(legacy.CUTOFF, len(products)) or ids - {p["product_id"] for p in products}:
            raise ValueError(f"invalid ranking coverage for {locale}/{query['query_id']}")
        score = ranking.normalized_gain(top, products)
        if not 0.0 <= score <= 1.0:
            raise ValueError(f"invalid nDCG {score}")
        scores[locale].append(score)
        rows.append({
            "locale": locale, "query_id": query["query_id"], "candidates": len(products),
            "ndcg_at_10": score, "top": [[p["product_id"], p["label"]] for p in top],
        })
    means = {locale: math.fsum(values) / len(values) for locale, values in scores.items()}
    value = math.fsum(means.values()) / len(means)
    status = "baseline"
    guards = {"coverage": "pass", "tokenizers": "pass"}
    delta = 0.0
    if args.incumbent is not None:
        original = json.loads(args.start.read_bytes())
        current = json.loads(args.incumbent.read_bytes())
        delta = value - current["equal_locale_mean"]
        guards["min_locale_delta_from_start"] = min(
            means[locale] - original["locale_means"][locale] for locale in ranking.LOCALES
        )
        status = "keep" if delta >= 0.0001 and guards["min_locale_delta_from_start"] >= -0.002 else "discard"
    args.output.mkdir(parents=True, exist_ok=False)
    save_gzip(args.output / "per-case.jsonl.gz", rows)
    save_gzip(args.output / "statistics.json.gz", [stats])
    files = ("ranking.py", "tune.py", "rank_benchmark.py")
    summary = {
        "run_id": args.output.name, "hypothesis": args.hypothesis,
        "compared_with": args.incumbent.parent.name if args.incumbent else None,
        "split": "train", "recipe": recipe, "development_counts": manifest["counts"],
        "data_sha256": manifest["files"]["train.jsonl.gz"],
        "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "code_sha256": {name: legacy.digest(Path(__file__).with_name(name).read_bytes()) for name in files},
        "locale_means": means, "equal_locale_mean": value, "delta": delta, "guards": guards, "status": status,
        "statistics_sha256": legacy.digest((args.output / "statistics.json.gz").read_bytes()),
        "per_case_sha256": legacy.digest((args.output / "per-case.jsonl.gz").read_bytes()),
        "elapsed_seconds": time.monotonic() - start,
    }
    (args.output / "result.json").write_text(legacy.json_line(summary))
    print(json.dumps({"status": status, "score": value, "delta": delta, "locale_means": means, "guards": guards}))


def freeze(args):
    initial = json.loads(args.start.read_bytes())
    selected = json.loads(args.incumbent.read_bytes())
    _, manifest = read_training(args.data)
    assert initial["data_sha256"] == selected["data_sha256"] == manifest["files"]["train.jsonl.gz"]
    for path, summary in ((args.start, initial), (args.incumbent, selected)):
        for name, expected in summary["code_sha256"].items():
            if legacy.digest(Path(__file__).with_name(name).read_bytes()) != expected:
                raise ValueError(f"code changed since development measurement: {name}")
        if legacy.digest(path.with_name("statistics.json.gz").read_bytes()) != summary["statistics_sha256"]:
            raise ValueError(f"changed statistics: {path}")
    # Carry the single retained recipe and its already-measured training statistics forward.
    with gzip.open(args.start.with_name("statistics.json.gz"), "rb") as source:
        baseline_stats = json.load(source)
    with gzip.open(args.incumbent.with_name("statistics.json.gz"), "rb") as source:
        selected_stats = json.load(source)
    stats_file = args.data / "stats.json.gz"
    save_gzip(stats_file, [{"legacy": baseline_stats, "selected": selected_stats}])
    freeze_path = args.data / "recipe.json"
    original = Path(__file__).resolve().parents[1] / "evidence/scale-1000"
    receipt = json.loads((original / "receipt.json").read_bytes())
    if not receipt["accepted"]:
        raise ValueError("original US reference did not pass")
    freeze_path.write_text(legacy.json_line({
        "selected": selected["recipe"],
        "legacy": initial["recipe"],
        "selected_development_run": selected["run_id"],
        "training_manifest_sha256": legacy.digest((args.data / "train-manifest.json").read_bytes()),
        "statistics_sha256": legacy.digest(stats_file.read_bytes()),
        "legacy_benchmark_sha256": legacy.digest(Path(legacy.__file__).read_bytes()),
        "freeze_code_sha256": selected["code_sha256"],
        "run_reference_us": json.loads((original / "summary.json").read_bytes())["run_id"],
        "reference_us_rows_sha256": receipt["remote_rows_sha256"],
        "reference_us_receipt_sha256": legacy.digest((original / "receipt.json").read_bytes()),
    }))
    print(freeze_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("hypothesis", choices=("initial", *ranking.HYPOTHESES, "freeze"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--incumbent", type=Path)
    parser.add_argument("--start", type=Path)
    args = parser.parse_args()
    if args.hypothesis == "freeze":
        if args.start is None or args.incumbent is None:
            parser.error("freeze requires --start and --incumbent")
        freeze(args)
    else:
        if args.output is None or (args.hypothesis != "initial" and (args.start is None or args.incumbent is None)):
            parser.error("trials require --output and incremental trials also require --start and --incumbent")
        evaluate(args)


if __name__ == "__main__":
    main()
