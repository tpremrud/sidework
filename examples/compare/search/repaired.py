"""Use title and brand BM25, with a preference for simple exclusions.

For "X without Y", assume the last noun-like word in each phrase names
the requested item and excluded component. A mention alone is ambiguous:
the component can describe compatibility. Prefer explicit absence over
uncertainty, then explicit bundles or other items. Within each tier use
BM25 on X, then product ID. Other queries keep the original ranking.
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


def singular(word):
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "xes", "sses")):
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def intent(words):
    if words.count("without") == 1:
        split = words.index("without")
        positive, negative = words[:split], words[split + 1:]
        if positive and negative and not {"and", "or", "with"}.intersection(negative):
            item, component = singular(positive[-1]), singular(negative[-1])
            if item != component:
                return positive, (item, component)
    return words, None


def preference(title, exclusion):
    if not exclusion:
        return 0
    item, component = exclusion
    words = tokens(title)
    absent = False
    mentions_item = False
    relation = None
    for i, word in enumerate(words):
        if word in {"with", "includes", "including", "plus", "and", "without", "no", "for"}:
            relation = word
            continue
        if singular(word) == item and relation is None:
            mentions_item = True
        if singular(word) != component:
            continue
        if relation in {"without", "no"} or words[i + 1:i + 3] == ["not", "included"]:
            absent = True
        elif relation in {"with", "includes", "including", "plus", "and"} or words[i + 1:i + 2] == ["included"]:
            return 2
    if not mentions_item:
        return 2
    return 0 if absent else 1


def rank(case, stats):
    count, average, df = stats
    positive, exclusion = intent(tokens(case["query"]))
    terms = sorted(set(positive))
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
        tier = preference(product["title"], exclusion)
        scored.append((tier, -round(score, 10), product["product_id"]))
    return [product_id for _, _, product_id in sorted(scored)[:10]]


if __name__ == "__main__":
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    stats = data["context"]["stats"][STATS_KEY]
    print(json.dumps({case["id"]: rank(case, stats) for case in data["cases"]}))
