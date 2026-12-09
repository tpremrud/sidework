"""Extract comparable win and loss cases from accepted multilingual rows."""

import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path


def delta(row):
    ranks = row["rankings"]
    return round(ranks["selected"]["ndcg_at_10"] - ranks["attributes"]["ndcg_at_10"], 12)


def compact(row):
    return {
        "locale": row["locale"], "query_id": row["query_id"], "query": row["query"],
        "delta_from_incumbent": delta(row),
        "incumbent": row["rankings"]["attributes"]["ndcg_at_10"],
        "selected": row["rankings"]["selected"]["ndcg_at_10"],
        "incumbent_first": row["rankings"]["attributes"]["top"][0],
        "selected_first": row["rankings"]["selected"]["top"][0],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    args = parser.parse_args()
    by_locale = defaultdict(list)
    opener = gzip.open if args.rows.suffix == ".gz" else open
    with opener(args.rows, "rt", encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            by_locale[row["locale"]].append(row)
    result = {}
    for locale, rows in sorted(by_locale.items()):
        ranked = sorted(rows, key=lambda row: (delta(row), row["query_id"]))
        result[locale] = {
            "losses": [compact(row) for row in ranked if delta(row) < 0][:10],
            "wins": [compact(row) for row in reversed(ranked) if delta(row) > 0][:10],
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
