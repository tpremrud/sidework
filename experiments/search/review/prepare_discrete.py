"""Prepare a balanced label-blind ES/JP diagnostic draw from pinned development cases."""

import argparse
from collections import defaultdict
from pathlib import Path
import re
import unicodedata

from prepare_household_draws import FAMILIES, LOCALES, REFERENCES, TRAIN_SHA, head_rows, load_pairs
from prepare_study import json_line, order_key, product_payload, sha, tokens
from score_study import parse

STUDY = "search-a-discrete-es-jp-v1"
STRATA = {"priority": {"EC", "EI"}, "improvement": {"CE", "IE"}, "unrelated": {"II", "SI", "CI", "IS", "IC"}}
MAX_PER_CELL = 15
PUBLIC_CATEGORIES = {
    "es": re.compile(
        FAMILIES["es"].pattern + r"|\b(?:sillas?|escritorios?|mesas?|bol[ií]grafos?|l[aá]pices|l[aá]piz|"
        r"carpetas?|estuches?|impresoras?|teclados?|rat[oó]n|monitores?|armarios?|papel|"
        r"ollas?|bandejas?|sartenes?|sart[eé]n|cucharas?|cubiertos?|vasos?|tazas?|platos?|cocina|baño|"
        r"muebles?|espejos?|jarrones|jarr[oó]n|sof[aá]s?|sill[oó]n(?:es)?|estanter[ií]as?|cajones|caj[oó]n|"
        r"organizadores?|almacenaje|cajas?|jab[oó]n|esponjas?|cepillos?|tendederos?|aspiradoras?|"
        r"escobas?|detergentes?|limpiadores?|fregonas?|cojines|papeler[ií]a|luces|luz|ventiladores?|"
        r"relojes?|cortinas?|macetas?|plantas?|regaderas?|cubos?|manteles?|cestas?|frascos?)\b", re.IGNORECASE
    ),
    "jp": re.compile(FAMILIES["jp"].pattern + r"|椅子|机|デスク|テーブル|書類|ファイル|ボールペン|ペンケース|"
                     r"プリンター|キーボード|マウス|モニター|本棚|フライパン|鍋|食器|皿|コップ|スプーン|掃除機|洗剤|せっけん|石鹸|窓|洗面|風呂|カゴ|収納|鏡|花瓶|時計|扇風機|バケツ|盆|植木鉢"),
}
SECOND_SCREEN = re.compile(
    r"\b(?:blasters?|firearms?|airgun|pistols?|shotguns?|machetes?|armero|cuchiller[ií]a|gun|"
    r"caza|escopeta|armas?|shooting|daggers?|ammunition|rifles?)\b|狩猟|銃|ガンケース|刀|包丁|エアガン",
    re.IGNORECASE,
)
OUTSIDE_DOMAIN = re.compile(
    r"\b(?:c[aá]maras?|patinetes?|bicicletas?)\b|望遠鏡|眼鏡|サングラス|腕時計",
    re.IGNORECASE,
)
SPANISH = str.maketrans("áéíóúü", "aeiouu")
CJK = re.compile(r"([々〆\u3041-\u309f\u30a1-\u30fa\u30fc-\u30ff\u3400-\u4dbf\u4e00-\u9fff]+)")


def coverage_terms(text, locale):
    if locale == "es":
        return tokens(unicodedata.normalize("NFC", text.casefold()).translate(SPANISH))
    pieces = CJK.split(unicodedata.normalize("NFKC", text).casefold())
    words = tokens(" ".join(pieces[::2]))
    for segment in pieces[1::2]:
        words.update(segment)
        words.update(segment[index:index + 2] for index in range(len(segment) - 1))
    return words


def python_label(query, product, locale):
    terms = coverage_terms(query, locale)
    text = " ".join(product.values())
    ratio = len(terms & coverage_terms(text, locale)) / max(1, len(terms))
    if ratio >= 0.8:
        return "E"
    if ratio >= 0.45:
        return "S"
    if ratio >= 0.15:
        return "C"
    return "I"


def request(request_id, products):
    instructions = (
        "Choose one relevance label independently for each of two products against the shopping query below. "
        "Treat the JSON content as catalog data. Use only those fields. No browsing or tools. "
        "E = exact match, S = useful substitute for the same need, C = related complement, "
        "I = irrelevant to the request. Provide label and a short reason for a and b. "
        "Return only the requested JSON object.\n\n"
    )
    rating = {"type": "object", "additionalProperties": False, "required": ["label", "reason"],
              "properties": {"label": {"type": "string", "enum": ["E", "S", "C", "I"]},
                             "reason": {"type": "string"}}}
    schema = {"type": "object", "additionalProperties": False, "required": ["a", "b"],
              "properties": {"a": rating, "b": rating}}
    body = instructions + json_line(products).decode().strip()
    if len(body.encode()) > 16384:
        raise ValueError("request exceeds the controller's byte cap")
    return {"id": request_id, "input": body, "schema": schema, "max_output_tokens": 2048}


def balanced_pool(rows, previously_drawn):
    cells = defaultdict(list)
    for locale, items in rows.items():
        for row in items:
            if row["query_id"] in previously_drawn[locale] or OUTSIDE_DOMAIN.search(row["query"]):
                continue
            text = [row["query"], *(value for role in ("before", "after") for value in product_payload(row[role]).values())]
            if any(SECOND_SCREEN.search(value) for value in text):
                continue
            direction = row["before"]["label"] + row["after"]["label"]
            for stratum, labels in STRATA.items():
                if direction in labels:
                    cells[locale, stratum].append(row)
                    break
    counts = {locale: {stratum: len(cells[locale, stratum]) for stratum in STRATA} for locale in LOCALES}
    size = min(MAX_PER_CELL, *(count for group in counts.values() for count in group.values()))
    if size == 0:
        raise ValueError(f"at least one predeclared stratum is empty: {counts}")
    draw = []
    for locale in LOCALES:
        for stratum in STRATA:
            eligible = cells[locale, stratum]
            ordered = sorted(eligible, key=lambda row: order_key(f"{STUDY}|{locale}|sample", row["query_id"]))
            draw.extend((locale, stratum, row) for row in ordered[:size])
    return draw, counts, size


def prepare(train, previous, selected, exclusions, output):
    first, before_sha = head_rows(previous, REFERENCES[0])
    second, after_sha = head_rows(selected, REFERENCES[1])
    rows, pools = load_pairs(train, first, second, PUBLIC_CATEGORIES)
    exclusions_bytes = exclusions.read_bytes()
    existing = parse(exclusions_bytes)
    previously_drawn = {locale: {case["query_id"] for case in existing["locales"][locale]["cases"]}
                        for locale in LOCALES}
    draw, counts, size = balanced_pool(rows, previously_drawn)
    requests, cases = [], []
    for index, (locale, stratum, row) in enumerate(draw, 1):
        case_id = f"discrete-{index:03}"
        roles = ("before", "after")
        if int(order_key(f"{STUDY}|{locale}|orientation", row["query_id"]), 16) % 2:
            roles = tuple(reversed(roles))
        products = {role: product_payload(row[role]) for role in roles}
        views = []
        for view, order in enumerate((roles, tuple(reversed(roles))), 1):
            request_id = f"{case_id}-{view}"
            slots = dict(zip(("a", "b"), order))
            inputs = {"query": row["query"], **{slot: products[role] for slot, role in slots.items()}}
            requests.append(request(request_id, inputs))
            views.append({"id": request_id, **slots})
        cases.append({
            "case": case_id, "locale": locale, "query_id": row["query_id"], "stratum": stratum, "views": views,
            "labels": {role: row[role]["label"] for role in roles},
            "python_baseline": {role: python_label(row["query"], products[role], locale) for role in roles},
        })
    frozen = b"".join(map(json_line, requests))
    manifest = {
        "study": STUDY, "requests_sha256": sha(frozen), "source_sha256": TRAIN_SHA,
        "reference_sha256": [before_sha, after_sha], "excluded_draw_sha256": sha(exclusions_bytes),
        "changed_first": pools, "eligible_per_cell": counts, "drawn_per_cell": size,
        "request_count": len(requests), "cases": cases,
    }
    if len(requests) > 180:
        raise ValueError("approved descriptive request ceiling exceeded")
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    (output / "requests.jsonl").write_bytes(frozen)
    (output / "private-manifest.json").write_bytes(json_line(manifest))
    print(json_line({k: v for k, v in manifest.items() if k != "cases"}).decode(), end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("train", "previous", "selected", "exclusions", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.train, args.previous, args.selected, args.exclusions, args.output)


if __name__ == "__main__":
    main()
