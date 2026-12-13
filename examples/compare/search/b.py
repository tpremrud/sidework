"""Rank by title and brand BM25, then matching color count, then product ID.

Infer type as the last word of the main phrase, before an accessory or
qualifier such as "with" or "for". Skip words seen in this list's brand
and color fields. Apply the same rule to the query and each title. This
English head-word heuristic can miss compounds, plurals and synonyms.
An unknown or different type gets no bonus. Color words already in a
title or brand retain their ordinary BM25 contribution.
"""

from collections import Counter
import json
import math
from pathlib import Path
import re
import sys


FIELDS = ("title", "brand")
STATS_KEY = "brand"
K1 = 1.2
B = 0.75


def tokens(text):
    return re.findall(r"[^\W_]+", text.casefold())


def subject(text, attributes):
    words = []
    for word in tokens(text):
        if word in {"with", "without", "for", "in", "by"}:
            break
        if word not in attributes:
            words.append(word)
    return words[-1] if words else None


def rank(case, stats):
    count, average, df = stats
    terms = sorted(set(tokens(case["query"])))
    attributes = {word for item in case["products"]
                  for field in ("brand", "color") for word in tokens(item[field])}
    wanted = subject(case["query"], attributes)
    scored = []
    for product in case["products"]:
        words = tokens(" ".join(product[field] for field in FIELDS))
        frequencies = Counter(words)
        norm = K1 * (1 - B + B * len(words) / average)
        score = 0.0
        for term in terms:
            frequency = frequencies[term]
            if frequency:
                hits = df.get(term, 0)
                idf = math.log1p((count - hits + 0.5) / (hits + 0.5))
                score += idf * frequency * (K1 + 1) / (frequency + norm)
        bonus = 0
        if wanted and subject(product["title"], attributes) == wanted:
            bonus = len(set(tokens(product["color"])).intersection(terms))
        scored.append((-round(score, 10), -bonus, product["product_id"]))
    return [product_id for _, _, product_id in sorted(scored)[:10]]


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    stats = data["context"]["stats"][STATS_KEY]
    print(json.dumps({case["id"]: rank(case, stats) for case in data["cases"]}))
