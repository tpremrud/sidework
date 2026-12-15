"""Grade one complete or explicitly filtered set of saved top-ten rankings."""

import json
import math
from pathlib import Path
import sys


GAINS = {"E": 1.0, "S": 0.1, "C": 0.01, "I": 0.0}
NAMES = {"E": "Exact", "S": "Substitute", "C": "Complement", "I": "Irrelevant"}
ACCEPT = {"exact": {"E"}, "acceptable": {"E", "S"}}


def unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return values


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)


def dcg(values):
    return math.fsum(value / math.log2(rank + 1) for rank, value in enumerate(values[:10], 1))


def display(product):
    title = "".join(char if char.isprintable() else " " for char in product["title"])
    return f"{product['product_id']} · {' '.join(title.split())[:100]}"


def grade(data, labels, output, rule):
    cases = data["cases"]
    ids = {case["id"] for case in cases}
    if not cases or len(ids) != len(cases) or output.keys() != ids:
        raise ValueError("Expected one ranking per case")
    accepted = ACCEPT[rule]
    rows = []
    for case in cases:
        key = case["id"]
        products = {item["product_id"]: item for item in case["products"]}
        judgments = labels[key]
        if not products or len(products) != len(case["products"]) or products.keys() != judgments.keys():
            raise ValueError("Product coverage differs from references")
        order = output[key]
        if (type(order) is not list or len(order) != min(10, len(products))
                or any(type(item) is not str or item not in products for item in order)
                or len(set(order)) != len(order)):
            raise ValueError("Expected distinct ranked IDs from this case")
        gains = {item: GAINS[label] for item, label in judgments.items()}
        ideal = dcg(sorted(gains.values(), reverse=True))
        if not ideal:
            raise ValueError("Undefined nDCG for a case without positive gain")
        score = round(dcg([gains[item] for item in order]) / ideal, 12)
        first = order[0]
        label = judgments[first]
        best = min(products, key=lambda item: (-gains[item], item))
        expected = "Any Exact" if rule == "exact" else "Exact or Substitute"
        if judgments[best] in accepted:
            expected += " e.g. " + display(products[best])
        else:
            expected += " (none judged)"
        rows.append({
            "id": key, "ok": label in accepted, "expected": expected,
            "actual": display(products[first]), "detail": f"{NAMES[label]} · nDCG@10 {score:.4f}",
            "severity": "critical" if label == "I" else "standard",
            "relevance": label, "ndcg": score,
        })
    metrics = {
        "Exact": sum(row["relevance"] == "E" for row in rows),
        "nDCG@10": math.fsum(row["ndcg"] for row in rows) / len(rows),
        "Irrelevant": sum(row["relevance"] == "I" for row in rows),
    }
    return {"metrics": metrics, "rows": rows}


if __name__ == "__main__":
    inputs, references, predictions, rule_name = sys.argv[1:]
    print(json.dumps(grade(read(inputs), read(references), read(predictions), rule_name)))
