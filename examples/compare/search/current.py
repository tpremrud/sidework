"""Rank each fixed product list with BM25 over title, brand and color."""

from collections import Counter
import json
import math
from pathlib import Path
import re
import sys


FIELDS = ("title", "brand", "color")
STATS_KEY = "attributes"
K1 = 1.2
B = 0.75


def tokens(text):
    return re.findall(r"[^\W_]+", text.casefold())


def rank(case, stats):
    count, average, df = stats
    terms = sorted(set(tokens(case["query"])))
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
        scored.append((-round(score, 10), product["product_id"]))
    return [product_id for _, product_id in sorted(scored)[:10]]


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    stats = data["context"]["stats"][STATS_KEY]
    print(json.dumps({case["id"]: rank(case, stats) for case in data["cases"]}))
