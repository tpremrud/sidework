"""Draw disjoint household-only ES and JP training pairs for an exploratory check."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re

from prepare_study import counts, json_line, order_key, request, sha, tokens

LOCALES = ("es", "jp")
LIMIT = 12
STUDY = "search-a-household-es-jp-v1"
TRAIN_SHA = "4c8147549b68efcb9d38a55d67d94975b2bc699e42bcfcb80a09129f1819f127"
REFERENCES = ("mlesci-261208-dev-00-initial", "mlesci-261208-dev-02-jp_bigrams")
FAMILIES = {
    "es": re.compile(r"\b(?:cortinas?|almohadas?|toallas?|colchas?|mantas?|edredones?|s[aá]banas?|camas?|estores?|alfombras?|coj[ií]n(?:es)?|colch[oó]n(?:es)?|luces|l[aá]mparas?|bombillas?|vasos?|tazas?|platos?|relojes?|estanter[ií]as?|libretas?|cuadernos?)\b", re.IGNORECASE),
    "jp": re.compile(r"カーテン|枕|毛布|タオル|布団|シーツ|マットレス|クッション|照明|ランプ|電球|カップ|マグ(?!ネット)|リビング|文房具|ノート(?!パソコン)|鉛筆"),
}
EXCLUSIONS = re.compile(
    r"\b(?:rifle|pistolas?|escopetas?|balas?|armas?|munici[oó]n|cuchillos?|armamento|"
    r"airsoft|paintball|guns?|weapons?|ammunition|knives|swords?)\b|銃|拳銃|弾薬|ナイフ|武器|刀剣|エアガン",
    re.IGNORECASE,
)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def head_rows(directory, expected_id):
    result = json.loads((directory / "result.json").read_bytes())
    case_path = directory / "per-case.jsonl.gz"
    if (result["run_id"] != expected_id or result["data_sha256"] != TRAIN_SHA
            or result["per_case_sha256"] != digest(case_path)):
        raise ValueError("development reference provenance differs")
    heads = {}
    with gzip.open(case_path, "rt", encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            if row["locale"] not in LOCALES:
                continue
            key = row["locale"], row["query_id"]
            if key in heads:
                raise ValueError(f"duplicate development reference: {key}")
            heads[key] = row["top"]
    return heads, result["per_case_sha256"]


def load_pairs(train, first, second, families=FAMILIES):
    if digest(train) != TRAIN_SHA or first.keys() != second.keys():
        raise ValueError("training digest or reference coverage changed")
    available = {locale: [] for locale in LOCALES}
    observed = set()
    pool = Counter()
    with gzip.open(train, "rt", encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            locale, query_id = row["locale"], row["query_id"]
            if locale not in LOCALES:
                continue
            key = locale, query_id
            observed.add(key)
            a, b = first[key][0], second[key][0]
            if a[0] == b[0]:
                continue
            pool[locale] += 1
            products = {p["product_id"]: p for p in row["products"]}
            before, after = products[a[0]], products[b[0]]
            public = (row["query"], before["title"], after["title"])
            fields = (*public, before["brand"], after["brand"], before["color"], after["color"])
            if not all(families[locale].search(text) for text in public):
                continue
            if any(EXCLUSIONS.search(text) for text in fields):
                continue
            if (before["label"], after["label"]) != (a[1], b[1]):
                raise ValueError(f"reference label mismatch: {key}")
            available[locale].append({
                "locale": locale, "query_id": query_id, "query": row["query"],
                "before": before, "after": after, "new_top": second[key],
            })
    if observed != first.keys():
        raise ValueError("one development source missed reference cases")
    return available, pool


def make_draw(locale, rows):
    def order(kind, case):
        return order_key(f"household-es-jp-v1|{locale}|{kind}", case["query_id"])

    sample = sorted(rows, key=lambda case: order("sample", case))[:LIMIT]
    if len(sample) < 5:
        raise ValueError(f"fewer than five screened cases for {locale}: {len(sample)}")
    queues = {
        "seeded_random": sorted(sample, key=lambda row: order("queue", row)),
        "title_coverage": sorted(sample, key=lambda row: (
            len(tokens(row["query"]) & tokens(row["after"]["title"]))
            - len(tokens(row["query"]) & tokens(row["before"]["title"])), order("queue", row))),
        "prior_rank_drop": sorted(sample, key=lambda row: (
            -next((index for index, product in enumerate(row["new_top"], 1)
                   if product[0] == row["before"]["product_id"]), 11), order("queue", row))),
    }
    return sample, {
        name: {"query_ids": [pair["query_id"] for pair in queue[:5]], **counts(queue[:5])}
        for name, queue in queues.items()
    }


def prepare(train, previous, selected, output):
    baseline, before_sha = head_rows(previous, REFERENCES[0])
    candidate, after_sha = head_rows(selected, REFERENCES[1])
    available, pool = load_pairs(train, baseline, candidate)
    requests, manifests = [], {}
    for locale in LOCALES:
        pairs, controls = make_draw(locale, available[locale])
        assignments = []
        for index, pair in enumerate(pairs, 1):
            case_id = f"household-{locale}-{index:02}"
            roles = ("before", "after")
            if int(order_key(f"{STUDY}|{locale}|orientation", pair["query_id"]), 16) % 2:
                roles = tuple(reversed(roles))
            views = []
            for view, order in enumerate((roles, tuple(reversed(roles))), 1):
                view_id = f"{case_id}-{view}"
                requests.append(request(view_id, pair, order))
                views.append({"id": view_id, "a": order[0], "b": order[1]})
            assignments.append({
                "case": case_id, "query_id": pair["query_id"], "views": views,
                "labels": {role: pair[role]["label"] for role in ("before", "after")},
                "product_ids": {role: pair[role]["product_id"] for role in ("before", "after")},
            })
        manifests[locale] = {
            "cases": assignments, "controls_first_five": controls, "sample_counts": counts(pairs),
            "changed_first": pool[locale], "eligible_after_screening": len(available[locale]),
        }
    frozen = b"".join(map(json_line, requests))
    manifest = {
        "study": STUDY, "state": "offline_exploratory_only", "requests_sha256": sha(frozen),
        "train_sha256": TRAIN_SHA, "reference_sha256": [before_sha, after_sha],
        "requests": len(requests), "locales": manifests,
    }
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    (output / "requests.jsonl").write_bytes(frozen)
    (output / "private-manifest.json").write_bytes(json_line(manifest))
    print(json_line({
        **manifest, "locales": {locale: {k: v for k, v in value.items() if k != "cases"}
                                for locale, value in manifests.items()},
    }).decode(), end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("train", "previous", "selected", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.train, args.previous, args.selected, args.output)


if __name__ == "__main__":
    main()
