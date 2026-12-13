"""Compare one complementary-match instruction on fresh paired ES/JP development cases."""

import argparse
from collections import defaultdict
from pathlib import Path

from prepare_discrete import (
    LOCALES, OUTSIDE_DOMAIN, PUBLIC_CATEGORIES, REFERENCES, SECOND_SCREEN, TRAIN_SHA,
    head_rows, load_pairs, python_label, request,
)
from prepare_study import json_line, order_key, product_payload, sha
from score_discrete import case_row, counts, labels
from score_study import parse, read_responses

STUDY = "search-a-discrete-es-jp-boundary-v1"
CELLS = ("irrelevant", "exact_control")
ARMS = ("original", "boundary")
ADDITION = (
    " Assign C only when the fields show a specific functional relationship to the requested product. "
    "Shared words or category alone are insufficient. If a stated form or compatibility requirement "
    "conflicts and the fields show no functional relationship, use I."
)


def select(rows, excluded):
    cells = defaultdict(list)
    for locale, items in rows.items():
        for item in items:
            if (item["query_id"] in excluded[locale] or OUTSIDE_DOMAIN.search(item["query"])):
                continue
            products = [product_payload(item[role]) for role in ("before", "after")]
            if any(SECOND_SCREEN.search(text) for text in
                   [item["query"], *(text for product in products for text in product.values())]):
                continue
            values = {item[role]["label"] for role in ("before", "after")}
            if "I" in values:
                cells[locale, "irrelevant"].append(item)
            elif "E" in values:
                cells[locale, "exact_control"].append(item)
    available = {locale: {cell: len(cells[locale, cell]) for cell in CELLS} for locale in LOCALES}
    size = min(9, *(n for group in available.values() for n in group.values()))
    if size == 0:
        raise ValueError(f"predeclared comparison cell is empty: {available}")
    draw = []
    for locale in LOCALES:
        for cell in CELLS:
            ranked = sorted(cells[locale, cell], key=lambda row: order_key(f"{STUDY}|{locale}|sample", row["query_id"]))
            draw.extend((locale, cell, row) for row in ranked[:size])
    return draw, available, size


def prepare(args):
    a, a_sha = head_rows(args.previous, REFERENCES[0])
    b, b_sha = head_rows(args.selected, REFERENCES[1])
    rows, _ = load_pairs(args.train, a, b, PUBLIC_CATEGORIES)
    household_bytes, discrete_bytes = (file.read_bytes() for file in (args.household, args.discrete))
    household, discrete = parse(household_bytes), parse(discrete_bytes)
    excluded = {
        locale: ({case["query_id"] for case in household["locales"][locale]["cases"]}
                 | {case["query_id"] for case in discrete["cases"] if case["locale"] == locale})
        for locale in LOCALES
    }
    draw, available, size = select(rows, excluded)
    requests, cases = [], []
    for offset, (locale, cell, row) in enumerate(draw, 1):
        case_id = f"boundary-{offset:03}"
        order = ("before", "after")
        if int(order_key(f"{STUDY}|{locale}|orientation", row["query_id"]), 16) % 2:
            order = tuple(reversed(order))
        arms = {}
        products = {role: product_payload(row[role]) for role in order}
        for arm in ARMS if offset % 2 else tuple(reversed(ARMS)):
            views = []
            for view, orientation in enumerate((order, tuple(reversed(order))), 1):
                view_id = f"{case_id}-{arm}-{view}"
                slots = dict(zip(("a", "b"), orientation))
                context = {"query": row["query"], **{slot: products[role] for slot, role in slots.items()}}
                entry = request(view_id, context)
                if arm == "boundary":
                    instructions, data = entry["input"].split("\n\n", 1)
                    entry["input"] = instructions + ADDITION + "\n\n" + data
                if len(entry["input"].encode()) > 16384:
                    raise ValueError("request exceeds the controller byte cap")
                requests.append(entry)
                views.append({"id": view_id, **slots})
            arms[arm] = views
        cases.append({
            "case": case_id, "locale": locale, "query_id": row["query_id"], "stratum": cell, "arms": arms,
            "labels": {role: row[role]["label"] for role in order},
            "python_baseline": {role: python_label(row["query"], products[role], locale) for role in order},
        })
    frozen = b"".join(map(json_line, requests))
    manifest = {
        "study": STUDY, "requests_sha256": sha(frozen), "source_sha256": TRAIN_SHA,
        "reference_sha256": [a_sha, b_sha], "excluded_sha256": [sha(household_bytes), sha(discrete_bytes)],
        "available": available, "drawn_per_cell": size, "request_count": len(requests), "cases": cases,
    }
    if len(requests) > 144:
        raise ValueError("boundary variant exceeded the remaining request ceiling")
    args.output.mkdir(parents=True, exist_ok=False, mode=0o700)
    (args.output / "requests.jsonl").write_bytes(frozen)
    (args.output / "private-manifest.json").write_bytes(json_line(manifest))
    print(json_line({k: v for k, v in manifest.items() if k != "cases"}).decode(), end="")


def compare(manifest_bytes, requests, responses):
    manifest = parse(manifest_bytes)
    if sha(requests) != manifest["requests_sha256"]:
        raise ValueError("requests differ from the frozen comparison")
    cases = manifest["cases"]
    actual = [parse(line)["id"] for line in requests.splitlines()]
    expected = {view["id"] for item in cases for group in item["arms"].values() for view in group}
    if len(expected) != 4 * len(cases) or len(actual) != len(expected) or set(actual) != expected:
        raise ValueError("incomplete or duplicate request assignments")
    ratings, failures, coverage = read_responses(responses, expected, labels)
    coverage["cases_expected"] = len(cases)
    coverage["cases_complete"] = sum(
        all(view["id"] in ratings for group in case["arms"].values() for view in group) for case in cases
    )
    result = {
        "schema": "sidework.search-discrete.boundary.v1", "study": manifest["study"],
        "requests_sha256": sha(requests), "responses_sha256": sha(responses), "manifest_sha256": sha(manifest_bytes),
        "coverage": coverage, "failures": failures,
    }
    if not coverage["stream_valid"] or len(ratings) != len(expected):
        return {**result, "status": "withheld"}
    rows = {
        arm: [case_row({**case, "views": case["arms"][arm]}, ratings) for case in cases] for arm in ARMS
    }
    arm_counts = {arm: counts(values) for arm, values in rows.items()}
    a, b = (arm_counts[arm] for arm in ARMS)
    look_again = (b["model_confusion"].get("IC", 0) < a["model_confusion"].get("IC", 0)
                  and b["model_confusion"].get("EE", 0) >= a["model_confusion"].get("EE", 0)
                  and b["model"]["priority_found"] >= a["model"]["priority_found"])
    return {
        **result, "status": "descriptive", "worth_independent_followup": look_again,
        "arms": arm_counts, "rows": rows,
        "locales": {locale: {arm: counts([row for row in values if row["locale"] == locale])
                             for arm, values in rows.items()} for locale in LOCALES},
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="operation", required=True)
    creator = commands.add_parser("prepare")
    for name in ("train", "previous", "selected", "household", "discrete", "output"):
        creator.add_argument(name, type=Path)
    grader = commands.add_parser("score")
    for name in ("manifest", "requests", "responses"):
        grader.add_argument(name, type=Path)
    grader.add_argument("--manifest-sha256", required=True)
    args = cli.parse_args()
    if args.operation == "prepare":
        prepare(args)
        return 0
    manifest, requests, responses = (path.read_bytes() for path in (args.manifest, args.requests, args.responses))
    if sha(manifest) != args.manifest_sha256:
        cli.error("sealed manifest digest mismatch")
    result = compare(manifest, requests, responses)
    print(json_line(result).decode(), end="")
    return int(result["status"] == "withheld")


if __name__ == "__main__":
    raise SystemExit(main())
