"""Stage one published ESCI Task 1 split across US, Spanish, and Japanese locales."""

import argparse
import gzip
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys

import pyarrow.parquet as parquet

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prepare import REVISION, SOURCE_SHA256, TEXT_COLUMNS, json_line, normalize_query, save_gzip, write_atomic

LOCALES = ("es", "jp", "us")
PUBLISHED_COUNTS = {"train": (33804, 781638), "test": (14496, 336373)}
LABELS = {"E", "S", "C", "I"}


def file_digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def check_source(path):
    if file_digest(path) != SOURCE_SHA256[path.name]:
        raise ValueError(f"wrong Git LFS content hash: {path}")


def read_judgments(path, split):
    check_source(path)
    table = parquet.read_table(
        path,
        columns=["query_id", "query", "product_id", "product_locale", "esci_label"],
        filters=[("split", "=", split), ("small_version", "=", 1), ("product_locale", "in", LOCALES)],
    )
    groups = {}
    for batch in table.to_batches(max_chunksize=65536):
        for row in batch.to_pylist():
            key = row["product_locale"], row["query_id"]
            query, labels = groups.setdefault(key, (row["query"], {}))
            product_id, label = row["product_id"], row["esci_label"]
            if query != row["query"] or product_id in labels or label not in LABELS:
                raise ValueError(f"inconsistent query, duplicate product or unknown label: {key}, {product_id}")
            labels[product_id] = label
    return groups


def read_products(path, keys):
    check_source(path)
    columns = ["product_locale", "product_id", *TEXT_COLUMNS]
    products = {}
    for batch in parquet.ParquetFile(path).iter_batches(columns=columns, batch_size=65536):
        for row in batch.to_pylist():
            key = row["product_locale"], row["product_id"]
            if key in keys:
                if key in products:
                    raise ValueError(f"duplicate product metadata: {key}")
                products[key] = {
                    "product_id": key[1],
                    **{
                        name: " ".join((row[column] or "").split())
                        for column, name in TEXT_COLUMNS.items()
                    },
                }
    if products.keys() != keys:
        raise ValueError(f"missing metadata for {len(keys - products.keys())} locale/product pairs")
    return products


def check_holdout(groups, output):
    manifest_path = output / "train-manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    if manifest["revision"] != REVISION or manifest["split"] != "train":
        raise ValueError("accepted training inputs must use the same source revision")
    train_path = output / "train.jsonl.gz"
    if file_digest(train_path) != manifest["files"][train_path.name]:
        raise ValueError("training input digest mismatch")
    normalized_test = {(locale, normalize_query(query)) for (locale, _), (query, _) in groups.items()}
    overlapping_ids = 0
    overlapping_text = 0
    with gzip.open(train_path, "rt", encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            overlapping_ids += (row["locale"], row["query_id"]) in groups
            overlapping_text += (row["locale"], normalize_query(row["query"])) in normalized_test
    if overlapping_ids or overlapping_text:
        raise ValueError(f"training queries overlap the held-out split: {overlapping_ids} IDs, {overlapping_text} normalized texts")
    return {
        "training_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "overlap_checks": {
            "query_ids": overlapping_ids,
            "normalized_query_text": overlapping_text,
            "scope": "within locale",
        },
    }


def records(groups, products):
    for locale, query_id in sorted(groups):
        query, labels = groups[locale, query_id]
        yield {
            "locale": locale,
            "query_id": query_id,
            "query": query,
            "products": [
                {**products[locale, product_id], "label": labels[product_id]}
                for product_id in sorted(labels)
            ],
        }


def prepare(source, output, split):
    manifest_path = output / f"{split}-manifest.json"
    if manifest_path.exists():
        raise ValueError("split already prepared; use a new directory for a new attempt")
    if split == "test":
        recipe_path = output / "recipe.json"
        if not recipe_path.is_file():
            raise ValueError("freeze the development recipe before opening held-out judgments")
        recipe = json.loads(recipe_path.read_bytes())
        if file_digest(output / "train-manifest.json") != recipe["training_manifest_sha256"]:
            raise ValueError("frozen training manifest digest mismatch")
        if file_digest(output / "stats.json.gz") != recipe["statistics_sha256"]:
            raise ValueError("frozen training statistics digest mismatch")
    groups = read_judgments(source / "examples.parquet", split)
    overlap = check_holdout(groups, output) if split == "test" else {}
    counts = {locale: {"queries": 0, "pairs": 0, "products": 0} for locale in LOCALES}
    ids = {locale: set() for locale in LOCALES}
    for (locale, query_id), (_, labels) in groups.items():
        if all(label == "I" for label in labels.values()):
            raise ValueError(f"zero ideal gain: {locale}, {query_id}")
        counts[locale]["queries"] += 1
        counts[locale]["pairs"] += len(labels)
        ids[locale].update(labels)
    for locale in LOCALES:
        counts[locale]["products"] = len(ids[locale])
    totals = {field: sum(counts[locale][field] for locale in LOCALES) for field in counts["us"]}
    if (totals["queries"], totals["pairs"]) != PUBLISHED_COUNTS[split]:
        raise ValueError(f"judgment counts disagree with the published {split} split: {totals}")
    products = read_products(
        source / "products.parquet",
        {(locale, product_id) for locale, product_ids in ids.items() for product_id in product_ids},
    )
    output.mkdir(parents=True, exist_ok=True)
    files = {}
    save_gzip(output / f"{split}.jsonl.gz", records(groups, products), files)
    manifest = {
        "dataset": "Amazon Shopping Queries Dataset (ESCI), Task 1",
        "revision": REVISION,
        "split": split,
        "raw_files_sha256": SOURCE_SHA256,
        "files": files,
        "counts": counts,
        "totals": totals,
        "pyarrow": version("pyarrow"),
        **overlap,
    }
    write_atomic(manifest_path, json_line(manifest).encode())
    print(json_line(manifest), end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split", choices=("train", "test"), required=True)
    args = parser.parse_args()
    prepare(args.source, args.output, args.split)
