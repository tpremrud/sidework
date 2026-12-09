"""Prepare reproducible US ESCI Task 1 inputs from Amazon's two Parquet files."""

import argparse
from collections import Counter
import gzip
import hashlib
from importlib.metadata import version
from pathlib import Path

import pyarrow.parquet as parquet

from benchmark import FIELDS, document, json_line, write_atomic

REVISION = "7916cdf6ab75a462e77f20ab40428a10923998d5"
SOURCE_SHA256 = {
    "examples.parquet": "4a735b693b4a424a6fc67f5be6e4c811495c488bbf66d02a602d308b2744263a",
    "products.parquet": "25124442d064d64b26f74082d6fa09438d679efc0c183cf28d19064a2b65a265",
}
TEXT_COLUMNS = {f"product_{name}": name for name in ("title", "brand", "color")}


def load_source_rows(path, columns):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != SOURCE_SHA256[path.name]:
            raise ValueError(f"wrong Git LFS content hash: {path}")
    for batch in parquet.ParquetFile(path).iter_batches(columns=columns, batch_size=65536):
        yield from batch.to_pylist()


def read_judgments(path):
    groups = {"train": {}, "test": {}}
    columns = ["query_id", "query", "product_id", "product_locale", "esci_label", "small_version", "split"]
    for row in load_source_rows(path, columns):
        if row["product_locale"] != "us" or row["small_version"] != 1:
            continue
        group = groups[row["split"]].setdefault(
            row["query_id"],
            {"query": row["query"], "query_id": row["query_id"], "locale": "us", "labels": {}},
        )
        if group["query"] != row["query"] or row["product_id"] in group["labels"]:
            raise ValueError(f"inconsistent query or duplicate judgment: {row['query_id']}")
        group["labels"][row["product_id"]] = row["esci_label"]
    if groups["train"].keys() & groups["test"].keys():
        raise ValueError("published query IDs overlap across splits")
    return groups


def normalize_query(query):
    return " ".join(query.casefold().split())


def read_products(path, ids):
    products = {}
    for row in load_source_rows(path, ["product_locale", "product_id", *TEXT_COLUMNS]):
        identity = row["product_id"]
        if row["product_locale"] == "us" and identity in ids:
            if identity in products:
                raise ValueError(f"duplicate product: {identity}")
            products[identity] = {
                "product_id": identity,
                **{name: " ".join((row[column] or "").split()) for column, name in TEXT_COLUMNS.items()},
            }
    if products.keys() != ids:
        raise ValueError(f"missing metadata for {len(ids - products.keys())} product IDs")
    return products


def save_gzip(path, lines, files):
    temporary = path.with_suffix(".partial")
    with temporary.open("wb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as archive:
        for line in lines:
            archive.write(json_line(line).encode())
    with temporary.open("rb") as archive:
        files[path.name] = hashlib.file_digest(archive, "sha256").hexdigest()
    temporary.replace(path)


def prepare(source, output):
    groups = read_judgments(source / "examples.parquet")
    test_text = {normalize_query(row["query"]) for row in groups["test"].values()}
    overlapping = [key for key, row in groups["train"].items() if normalize_query(row["query"]) in test_text]
    for key in overlapping:
        del groups["train"][key]

    ids = {split: {key for group in items.values() for key in group["labels"]} for split, items in groups.items()}
    products = read_products(source / "products.parquet", ids["train"] | ids["test"])
    output.mkdir(parents=True, exist_ok=True)
    if (output / "manifest.json").exists():
        raise ValueError("inputs already prepared; use a new directory")
    files = {}
    counts = {}
    for split, queries in groups.items():
        def records():
            for key in sorted(queries):
                group = queries[key]
                labels = group["labels"]
                if not set(labels.values()) & {"E", "S", "C"}:
                    raise ValueError(f"zero ideal gain: {key}")
                yield {
                    "locale": group["locale"],
                    "query_id": group["query_id"],
                    "query": group["query"],
                    "products": [{**products[pid], "label": labels[pid]} for pid in sorted(labels)],
                }
        save_gzip(output / f"{split}.jsonl.gz", records(), files)
        counts[split] = {
            "queries": len(queries),
            "pairs": sum(len(group["labels"]) for group in queries.values()),
            "products": len(ids[split]),
        }
    stats = {}
    for variant in FIELDS:
        frequencies = Counter()
        total_length = 0
        for pid in ids["train"]:
            words = document(products[pid], variant)
            frequencies.update(set(words))
            total_length += len(words)
        stats[variant] = [len(ids["train"]), total_length / len(ids["train"]), dict(frequencies)]
    save_gzip(output / "stats.json.gz", [stats], files)
    manifest = {
        "dataset": "Amazon Shopping Queries Dataset (ESCI), Task 1, US",
        "revision": REVISION,
        "raw_files_sha256": SOURCE_SHA256,
        "files": files,
        "counts": counts,
        "development_removed_normalized_query_overlap": len(overlapping),
        "pyarrow": version("pyarrow"),
    }
    write_atomic(output / "manifest.json", json_line(manifest).encode())
    print(json_line(manifest), end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.output)
