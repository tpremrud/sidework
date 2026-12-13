"""Run a tiny local keyword ranker on a label-free SideWork task."""

import argparse
import json
from pathlib import Path
import re


CATALOG = (
    ("lamp-blue", "Blue desk lamp", "study task lighting"),
    ("lamp-red", "Red desk lamp", "portable task lighting"),
    ("kettle-glass", "Glass kettle for steel stovetops", "stovetop brewing"),
    ("kettle-steel", "Stainless steel kettle", "electric brewing"),
    ("chair-metal", "Metal chair for oak decor", "metal furniture"),
    ("chair-oak", "Solid oak chair", "oak dining furniture"),
    ("mug-red", "Red ceramic mug", "white glaze collection"),
    ("mug-white", "White ceramic mug", "plain kitchenware"),
    ("thermos-steel", "Stainless vacuum flask", "insulated thermos"),
)


def tokens(text):
    return set(re.findall(r"[^\W_]+", text.casefold()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path)
    parser.add_argument("--ranker", choices=("rollback", "title"), required=True)
    args = parser.parse_args()
    task = json.loads(args.task.read_text(encoding="utf-8"))
    if task["schema"] != "sidework.search-checks.assignment.v1":
        parser.error("Expected a personal search-check assignment.")
    tag_weight = 2 if args.ranker == "rollback" else 0
    products = [(product_id, tokens(title), tokens(tags)) for product_id, title, tags in CATALOG]
    results = []
    for row in task["rows"]:
        query = tokens(row["query"])
        negative_score, product_id = min(
            (-len(query & title) - tag_weight * len(query & tags), product_id)
            for product_id, title, tags in products
        )
        if negative_score < 0:
            results.append({"id": row["id"], "actual": product_id})
    print(json.dumps({
        "schema": "sidework.search-checks.reply.v1",
        "assignment_sha256": task["assignment_sha256"], "results": results,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
