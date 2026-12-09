"""Read ESCI ranking rows without the original parquet files."""

import argparse
import gzip
import json
from pathlib import Path
import textwrap


def read_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as source:
        for line in source:
            yield json.loads(line)


def print_query(row):
    labels = {"E": "Exact", "S": "Substitute", "C": "Complement", "I": "Irrelevant"}
    names = {"baseline": "Before · title", "attributes": "After · title + brand + color"}
    print(f'“{row["query"]}”')
    print(f'ESCI {row["locale"]} query {row["query_id"]} · {row["candidate_count"]} judged products')
    for name in sorted(row["rankings"], key=lambda variant: (variant != "baseline", variant)):
        ranking = row["rankings"][name]
        print(f'\n{names.get(name, name)} · nDCG@10 {ranking["ndcg_at_10"]:.4f}')
        for product in ranking["top"]:
            prefix = f'{product["rank"]:>2}. {labels[product["label"]]} · '
            print(textwrap.fill(product["title"], width=60, initial_indent=prefix, subsequent_indent="    "))
            print(f'    {product["product_id"]}')


def query_delta(row, variant):
    ranks = row["rankings"]
    return round(ranks[variant]["ndcg_at_10"] - ranks["baseline"]["ndcg_at_10"], 12)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--query-id")
    operation.add_argument("--extremes", metavar="VARIANT")
    args = parser.parse_args()
    if args.query_id:
        for row in read_rows(args.rows):
            if str(row["query_id"]) == args.query_id:
                print_query(row)
                return
        parser.error(f"query ID not found: {args.query_id}")
    deltas = []
    for row in read_rows(args.rows):
        deltas.append((query_delta(row, args.extremes), row["query_id"], row["query"]))
    deltas.sort()
    record = {
        "wins": sum(delta > 0 for delta, *_ in deltas),
        "ties": sum(delta == 0 for delta, *_ in deltas),
        "losses": sum(delta < 0 for delta, *_ in deltas),
        "largest_losses": deltas[:10],
        "largest_wins": list(reversed(deltas[-10:])),
    }
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
