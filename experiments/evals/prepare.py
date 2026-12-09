"""Build a reproducible sample and retain the exact upstream scoring code."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile


BFCL_VERSION = "2026.3.23"
BFCL_DATA = "bfcl_eval/data/BFCL_v4_multiple.json"
BFCL_GOLD = "bfcl_eval/data/possible_answer/BFCL_v4_multiple.json"
SQUAD_REV = "eee5fdbf62f8613a7812b03419e6b29617b74fd1"
MODEL = "onnx-community/tinyroberta-squad2-ONNX"
MODEL_REV = "7c9f69b7e6228375169a4553bcfa6639152e3a69"
WDC = "wdcproducts80cc20rnd"
MODEL_ROOT = f"https://huggingface.co/{MODEL}/resolve/{MODEL_REV}"
SOURCES = {
    "wdc.zip": (
        "https://data.dws.informatik.uni-mannheim.de/largescaleproductcorpus/data/wdc-products/80pair.zip",
        "b2044939cee5ea6f12148a2f3551508de3cb77660dfc91767c44daaf9d8a9c4a",
    ),
    "squad.json": (
        "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json",
        "80a5225e94905956a6446d296ca1093975c4d3b3260f1d6c8f68bc2ab77182d8",
    ),
    "evaluate-v2.0.py": (
        f"https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/{SQUAD_REV}/evaluate-v2.0.py",
        "710840ce2c2c61716334c056777032f24660b83eb9869a451036e6a24d8103c4",
    ),
    "bfcl.whl": (
        "https://files.pythonhosted.org/packages/ba/41/ed458527c770c50225b60bae3b0c3444b26804ee455fa2d8f187018d2cb2/bfcl_eval-2026.3.23-py3-none-any.whl",
        "3bb6dfa5f0c68ad403c9ec50b00db2bb3b4cc9b38ab1ff33f48fe30d853d3a0a",
    ),
    "tokenizer.json": (
        f"{MODEL_ROOT}/tokenizer.json",
        "7b62d797c95d1563d3467f48daad0eca3e150f2d587e7e687b557c9ef1b25473",
    ),
    "model.onnx": (
        f"{MODEL_ROOT}/onnx/model_quantized.onnx",
        "4db70e7a019e32bf652fb9d30a5c24d18b6949fae2f1dd00d9fe6d43052b77cd",
    ),
}
BFCL_SCORER = (
    "bfcl_eval/constants/enums.py",
    "bfcl_eval/constants/type_mappings.py",
    "bfcl_eval/eval_checker/ast_eval/ast_checker.py",
    "bfcl_eval/eval_checker/ast_eval/type_convertor/java_type_converter.py",
    "bfcl_eval/eval_checker/ast_eval/type_convertor/js_type_converter.py",
)


def digest(data):
    return sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False) + "\n").encode()


def load_lines(data):
    return [json.loads(line) for line in data.splitlines()]


def sample(rows, count, key, salt):
    ordered = sorted(rows, key=lambda row: digest(f"sidework-dec8:{salt}:{key(row)}".encode()))
    if len(ordered) < count:
        raise ValueError(f"Insufficient rows for {salt}: {len(ordered)}")
    return ordered[:count]


def source(cache, name, fetch):
    url, expected = SOURCES[name]
    path = cache / name
    if fetch and not path.exists():
        with urlopen(url, timeout=90) as response:
            payload = response.read()
        if digest(payload) != expected:
            raise ValueError(f"Unexpected source digest for {name}")
        path.write_bytes(payload)
    payload = path.read_bytes()
    if digest(payload) != expected:
        raise ValueError(f"Unexpected source digest for {name}")
    return payload


def wdc_cases(archive):
    def offers(split):
        with archive.open(f"{WDC}{split}.json.gz") as handle:
            return load_lines(gzip.decompress(handle.read()))

    def ids(rows):
        return {row[f"cluster_id_{side}"] for row in rows for side in ("left", "right")}

    train = offers("000un_train_large")
    dev = offers("000un_valid_large")
    test = offers("100un_gs")
    seen = ids(train) | ids(dev)
    test = [row for row in test if ids([row]).isdisjoint(seen)]
    for partition, rows in (("development", dev), ("holdout", test)):
        for label in (0, 1):
            eligible = [row for row in rows if row["label"] == label and (label or row["is_hard_negative"])]
            for row in sample(eligible, 12, lambda row: row["pair_id"], f"wdc:{partition}:{label}"):
                yield {
                    "suite": "wdc", "split": partition, "id": row["pair_id"],
                    "input": [row["title_left"], row["title_right"]],
                    "entities": [row["cluster_id_left"], row["cluster_id_right"]],
                    "gold": row["label"], "hard_negative": bool(row["is_hard_negative"]),
                }


def squad_cases(dataset):
    articles = dataset["data"]
    ordered = sample(articles, len(articles), lambda article: article["title"], "squad:article")
    for partition, selected in (("development", ordered[:len(ordered)//2]),
                                ("holdout", ordered[len(ordered)//2:])):
        rows = [
            {"suite": "squad", "split": partition, "id": qa["id"],
             "input": {"question": qa["question"], "context": paragraph["context"]},
             "article": article["title"], "gold": [answer["text"] for answer in qa["answers"]]}
            for article in selected for paragraph in article["paragraphs"] for qa in paragraph["qas"]
        ]
        for answerable in (False, True):
            count = 6 if partition == "development" else 12
            yield from sample([row for row in rows if bool(row["gold"]) == answerable],
                              count, lambda row: row["id"], f"squad:{partition}:{answerable}")


def bfcl_cases(archive):
    questions = load_lines(archive.read(BFCL_DATA))
    gold = {row["id"]: row["ground_truth"] for row in load_lines(archive.read(BFCL_GOLD))}
    eligible = [row for row in questions if len(row["question"]) == 1 and len(row["function"]) > 1]
    for row in sample(eligible, 24, lambda row: row["id"], "bfcl:multiple"):
        yield {
            "suite": "bfcl", "split": "holdout", "id": row["id"],
            "input": {"question": row["question"][0][0]["content"], "tools": row["function"]},
            "gold": gold[row["id"]],
        }


def prepare(cache, bundle, fetch):
    for name in ("wdc.zip", "squad.json", "bfcl.whl", "evaluate-v2.0.py"):
        source(cache, name, fetch)
    bundle.mkdir(parents=True)
    vendor = bundle / "vendor"
    vendor.mkdir()
    (vendor / "evaluate-v2.0.py").write_bytes((cache / "evaluate-v2.0.py").read_bytes())
    with ZipFile(cache / "wdc.zip") as wdc, ZipFile(cache / "bfcl.whl") as bfcl:
        for name in BFCL_SCORER:
            bfcl.extract(name, vendor)
        rows = [
            *wdc_cases(wdc),
            *squad_cases(json.loads((cache / "squad.json").read_bytes())),
            *bfcl_cases(bfcl),
        ]
        bfcl_hashes = {name: digest(bfcl.read(name)) for name in (BFCL_DATA, BFCL_GOLD, *BFCL_SCORER)}
    case_data = b"".join(map(json_bytes, rows))
    (bundle / "cases.jsonl").write_bytes(case_data)
    (bundle / "sources.json").write_bytes(json_bytes({
        "sources": {name: {"url": url, "sha256": hash_} for name, (url, hash_) in SOURCES.items()},
        "cases_sha256": digest(case_data),
        "bfcl_version": BFCL_VERSION, "bfcl_members_sha256": bfcl_hashes,
        "squad_scorer_revision": SQUAD_REV, "model_revision": MODEL_REV,
        "wdc": {"train": "000un_train_large", "development": "000un_valid_large", "holdout": "100un_gs"},
    }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--fetch-model", action="store_true")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    if args.fetch_model:
        for name in ("tokenizer.json", "model.onnx"):
            source(args.cache, name, True)
    prepare(args.cache, args.bundle, args.fetch)
