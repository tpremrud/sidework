"""Convert the pinned US snapshot into a fresh, private comparison directory."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile


HERE = Path(__file__).resolve().parent
PINS = {
    "stats.json.gz": "d7f2fb8ac043dcb9e8105035c91cbebf0faeca1122e768a3a002174bb607fb88",
    "test.jsonl.gz": "2eafef978d0e36f856c467bb5a39949447bab8c85bc044f1397c40a136757b07",
}
FEATURED = {1: 80253, 2: 91984, 6: 30202}


def source(folder, filename):
    raw = (folder / filename).read_bytes()
    if sha256(raw).hexdigest() != PINS[filename]:
        raise ValueError(f"Unexpected source bytes for {filename}")
    return gzip.decompress(raw)


def convert(rows):
    by_id = {row["query_id"]: row for row in rows}
    if len(by_id) != len(rows) or any(row["locale"] != "us" for row in rows):
        raise ValueError("Expected unique US query IDs")
    remaining = iter(sorted(by_id.keys() - set(FEATURED.values())))
    cases, labels, mapping = [], {}, {}
    for number in range(1, len(rows) + 1):
        query_id = FEATURED[number] if number in FEATURED else next(remaining)
        row = by_id[query_id]
        key = f"q{number:03d}"
        mapping[key] = query_id
        items = sorted(row["products"], key=lambda item: item["product_id"])
        labels[key] = {item["product_id"]: item["label"] for item in items}
        if len(labels[key]) != len(items):
            raise ValueError("Duplicate product in query")
        title = "".join(c if c.isprintable() else " " for c in row["query"])
        cases.append({
            "id": key, "title": title, "query": row["query"],
            "products": [{k: p[k] for k in ("product_id", "title", "brand", "color")} for p in items],
        })
    return cases, labels, mapping


def write(path, value):
    raw = (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    if path.suffix == ".gz":
        raw = gzip.compress(raw, compresslevel=6, mtime=0)
    path.write_bytes(raw)


def prepare(folder, destination):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a fresh private directory")
    stats = json.loads(source(folder, "stats.json.gz"))
    rows = [json.loads(line) for line in source(folder, "test.jsonl.gz").splitlines()]
    cases, labels, mapping = convert(rows)
    if len(cases) != 8956 or sum(map(len, labels.values())) != 181701:
        raise ValueError("Historical population mismatch")
    config = json.loads((HERE / "comparison.json").read_text(encoding="utf-8"))
    config.update(cases="cases.json.gz", references="labels.json.gz")
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "search"
        stage.mkdir(mode=0o700)
        write(stage / config["cases"], {"cases": cases, "context": {"stats": stats}})
        write(stage / config["references"], labels)
        write(stage / "case-map.json", mapping)
        write(stage / "comparison.json", config)
        for script in ["grade.py", *(entry["file"] for entry in config["candidates"])]:
            if (HERE / script).is_file():
                shutil.copyfile(HERE / script, stage / script)
            else:
                print(f"Install reviewed {script} before running the comparison.")
        stage.rename(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.destination)
