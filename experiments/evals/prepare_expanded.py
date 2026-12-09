"""Create disjoint development and final inputs from the pinned source archives."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from prepare import BFCL_DATA, BFCL_GOLD, WDC, digest, json_bytes, load_lines, sample, source


def cluster_ids(rows):
    return {cluster for row in rows for cluster in row["entities"]}


def wdc_rows(archive, split):
    raw = gzip.decompress(archive.read(f"{WDC}{split}.json.gz"))
    return [
        {"suite": "wdc", "id": row["pair_id"], "input": [row["title_left"], row["title_right"]],
         "entities": [row["cluster_id_left"], row["cluster_id_right"]],
         "gold": row["label"], "hard_negative": bool(row["is_hard_negative"])}
        for row in load_lines(raw)
    ]


def wdc(cache, prior):
    with ZipFile(cache / "wdc.zip") as archive:
        train = wdc_rows(archive, "000un_train_large")
        valid = wdc_rows(archive, "000un_valid_large")
        test = wdc_rows(archive, "100un_gs")
    prior_final = [row for row in prior if row["split"] == "holdout"]
    prior_entities = cluster_ids(prior_final)
    seen = cluster_ids(train + valid)
    dev = [row for row in valid if prior_entities.isdisjoint(row["entities"])]
    final = [row for row in test if (seen | prior_entities).isdisjoint(row["entities"])]
    return dev, final, {
        "published_validation": len(valid), "published_test": len(test),
        "excluded_test_seen_in_source_development": sum(not seen.isdisjoint(r["entities"]) for r in test),
        "excluded_test_prior_smoke_holdout_entity": sum(not prior_entities.isdisjoint(r["entities"]) for r in test),
        "final_unique_entities": len(cluster_ids(final)),
        "final_positive": sum(r["gold"] for r in final),
        "final_hard_negatives": sum(r["hard_negative"] and not r["gold"] for r in final),
    }


def squad(cache, prior):
    articles = json.loads((cache / "squad.json").read_bytes())["data"]
    old_development = {row["article"] for row in prior if row["split"] == "development"}
    old_holdout = {row["article"] for row in prior if row["split"] == "holdout"}
    available = [a for a in articles if a["title"] not in old_holdout | old_development]
    dev_titles = old_development | {a["title"] for a in sample(available, 2, lambda a: a["title"], "expanded:squad")}
    groups = ([], [])
    dropped = 0
    for article in articles:
        title = article["title"]
        for paragraph in article["paragraphs"]:
            for qa in paragraph["qas"]:
                if title in old_holdout:
                    dropped += 1
                    continue
                row = {
                    "suite": "squad", "id": qa["id"], "article": title,
                    "input": {"question": qa["question"], "context": paragraph["context"]},
                    "gold": [answer["text"] for answer in qa["answers"]],
                }
                groups[int(title not in dev_titles)].append(row)
    return *groups, {
        "published_dev_questions": sum(map(len, groups)) + dropped,
        "excluded_smoke_holdout_articles": sorted(old_holdout),
        "excluded_smoke_holdout_questions": dropped, "dev_articles": sorted(dev_titles),
        "final_articles": sorted({a["article"] for a in groups[1]}),
        "final_unanswerable": sum(not r["gold"] for r in groups[1]),
    }


UNRELATED_TOOL = re.compile(
    r"\b(exploit|malware|phishing|ransomware|port scan|sql injection|weapon|firearm|pathogen)\b", re.I
)


def bfcl(cache, prior):
    with ZipFile(cache / "bfcl.whl") as archive:
        questions = load_lines(archive.read(BFCL_DATA))
        gold = {row["id"]: row["ground_truth"] for row in load_lines(archive.read(BFCL_GOLD))}
    excluded = {row["id"] for row in prior}
    excluded_scope = []
    eligible = []
    for row in questions:
        if row["id"] in excluded or len(row["question"]) != 1 or len(row["function"]) < 2:
            continue
        question = row["question"][0][0]["content"]
        tool_names = " ".join(tool["name"].replace("_", " ").replace(".", " ") for tool in row["function"])
        if UNRELATED_TOOL.search(question + " " + tool_names):
            excluded_scope.append(row["id"])
            continue
        eligible.append({"suite": "bfcl", "id": row["id"], "input": {"question": question,
                         "tools": row["function"]}, "gold": gold[row["id"]]})
    ordered = sample(eligible, len(eligible), lambda r: r["id"], "expanded:bfcl")
    return ordered[:40], ordered[40:], {
        "published_multiple_cases": len(questions), "excluded_smoke_ids": sorted(excluded),
        "excluded_scope_ids": excluded_scope, "offline": True,
    }


def prepare(cache, prior_bundle, root):
    for name in ("wdc.zip", "squad.json", "bfcl.whl", "evaluate-v2.0.py"):
        source(cache, name, False)
    previous = load_lines((prior_bundle / "cases.jsonl").read_bytes())
    provenance = json.loads((prior_bundle / "sources.json").read_bytes())
    groups = {"development": [], "holdout": []}
    coverage = {}
    for pick in (wdc, squad, bfcl):
        name = pick.__name__
        dev, final, coverage[name] = pick(cache, [row for row in previous if row["suite"] == name])
        dev_ids, final_ids = ({row["id"] for row in rows} for rows in (dev, final))
        old_ids = {row["id"] for row in previous if row["suite"] == name}
        if len(dev_ids) != len(dev) or len(final_ids) != len(final) or final_ids & (dev_ids | old_ids):
            raise ValueError(f"{name}: duplicate or exposed final ID")
        for partition, rows in (("development", dev), ("holdout", final)):
            groups[partition].extend(dict(row, split=partition) for row in rows)
    root.mkdir(parents=True)
    # Each subprocess receives only its assigned split directory.
    for partition, rows in groups.items():
        bundle = root / partition
        shutil.copytree(prior_bundle / "vendor", bundle / "vendor")
        payload = b"".join(map(json_bytes, rows))
        (bundle / "cases.jsonl").write_bytes(payload)
        (bundle / "sources.json").write_bytes(json_bytes(dict(provenance, cases_sha256=digest(payload))))
    (root / "partitions.json").write_bytes(json_bytes({
        "prior_cases_sha256": provenance["cases_sha256"], "selection": coverage,
        "counts": {name: dict(Counter(row["suite"] for row in rows)) for name, rows in groups.items()},
        "digests": {name: digest((root / name / "cases.jsonl").read_bytes()) for name in groups},
    }))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("prior_bundle", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    prepare(args.cache, args.prior_bundle, args.root)
