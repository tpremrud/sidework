"""Grade label-blind ES/JP reversed-view classification from saved response text."""

import argparse
from collections import Counter
from pathlib import Path

from prepare_study import json_line, sha
from score_study import parse, read_responses, validate_inputs

LABELS = {"E", "S", "C", "I"}
ROLES = ("before", "after")
PRIORITY = {"EC", "EI"}
REVERSE = {"CE", "IE"}


def labels(text):
    response = parse(text)
    if type(response) is not dict or set(response) != {"a", "b"}:
        raise ValueError("discrete response must include two slots")
    for slot in response.values():
        if (type(slot) is not dict or set(slot) != {"label", "reason"}
                or slot["label"] not in LABELS or type(slot["reason"]) is not str):
            raise ValueError("invalid discrete rating")
    return {name: slot["label"] for name, slot in response.items()}


def case_row(case, ratings):
    views = []
    for view in case["views"]:
        output = ratings[view["id"]]
        views.append({view[slot]: output[slot] for slot in ("a", "b")})
    return {
        "case": case["case"], "locale": case["locale"], "query_id": case["query_id"],
        "stratum": case["stratum"], "labels": case["labels"], "views": views,
        "python_baseline": case["python_baseline"],
    }


def counts(rows):
    expected = 4 * len(rows)
    correct = python_correct = agreement = complete_agreement = 0
    priority_found = reverse_found = false_priorities = false_reversals = 0
    base_priority_found = base_false_priorities = base_reverse_found = base_false_reversals = 0
    confusion = Counter()
    for row in rows:
        actual = "".join(row["labels"][role] for role in ROLES)
        python = "".join(row["python_baseline"][role] for role in ROLES)
        predicted = ["".join(view[role] for role in ROLES) for view in row["views"]]
        for view in row["views"]:
            for role in ROLES:
                gold, model = row["labels"][role], view[role]
                correct += gold == model
                python_correct += gold == row["python_baseline"][role]
                confusion[gold + model] += 1
        agreement += sum(a == b for a, b in zip(*predicted))
        complete_agreement += predicted[0] == predicted[1]
        flags_priority = all(value in PRIORITY for value in predicted)
        flags_reverse = all(value in REVERSE for value in predicted)
        priority_found += flags_priority and actual in PRIORITY
        reverse_found += flags_reverse and actual in REVERSE
        false_priorities += flags_priority and actual not in PRIORITY
        false_reversals += flags_reverse and actual not in REVERSE
        base_priority_found += python in PRIORITY and actual in PRIORITY
        base_reverse_found += python in REVERSE and actual in REVERSE
        base_false_priorities += python in PRIORITY and actual not in PRIORITY
        base_false_reversals += python in REVERSE and actual not in REVERSE
    return {
        "pairs": len(rows), "label_predictions": expected,
        "model_label_correct": correct, "python_label_correct": python_correct,
        "agreed_products": agreement, "products_with_two_views": expected // 2, "agreed_pairs": complete_agreement,
        "model_confusion": dict(confusion),
        "model": {"priority_found": priority_found, "false_priorities": false_priorities,
                  "reverse_found": reverse_found, "false_reversals": false_reversals},
        "python": {"priority_found": base_priority_found, "false_priorities": base_false_priorities,
                   "reverse_found": base_reverse_found, "false_reversals": base_false_reversals},
    }


def score(manifest, requests, responses):
    cases, expected = validate_inputs(manifest, requests, False)
    ratings, failures, coverage = read_responses(responses, expected, labels)
    complete = [case for case in cases if all(view["id"] in ratings for view in case["views"])]
    coverage.update(pairs_expected=len(cases), pairs_complete=len(complete))
    result = {
        "schema": "sidework.search-discrete.score.v1", "study": manifest["study"], "scope": "stratified descriptive",
        "requests_sha256": sha(requests), "responses_sha256": sha(responses), "coverage": coverage,
        "failures": [{"id": key, "status": value} for key, value in sorted(failures.items())],
    }
    if not coverage["stream_valid"] or len(complete) != len(cases):
        return {**result, "status": "withheld"}
    rows = [case_row(case, ratings) for case in complete]
    locales = sorted({row["locale"] for row in rows})
    strata = sorted({row["stratum"] for row in rows})
    return {
        **result, "status": "descriptive",
        "aggregate": counts(rows),
        "locales": {locale: counts([row for row in rows if row["locale"] == locale]) for locale in locales},
        "strata": {
            f"{locale}/{stratum}": counts([r for r in rows if (r["locale"], r["stratum"]) == (locale, stratum)])
            for locale in locales for stratum in strata
        },
        "rows": rows,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "requests", "responses"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--manifest-sha256", required=True)
    args = cli.parse_args()
    manifest, requests, responses = (path.read_bytes() for path in (args.manifest, args.requests, args.responses))
    if sha(manifest) != args.manifest_sha256:
        cli.error("sealed manifest does not match the independent digest")
    result = score(parse(manifest), requests, responses)
    print(json_line({**result, "manifest_sha256": sha(manifest)}).decode(), end="")
    return int(result["status"] == "withheld")


if __name__ == "__main__":
    raise SystemExit(main())
