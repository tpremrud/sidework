"""Score the frozen two-view search study. Never dispatches or retries a request."""

import argparse
from collections import Counter
import json
from pathlib import Path

from prepare_study import LABELS, json_line, sha

VERSION = "sidework.search-triage.score.v1"
PRIORITY = {"EC", "EI"}
REVERSE = {"CE", "IE"}
OUTPUT_FIELDS = {*LABELS, "reason"}


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate JSON field")
    return value


def parse(data):
    try:
        return json.loads(data, object_pairs_hook=unique)
    except RecursionError as error:
        raise ValueError("JSON value nests too deeply") from error


def parsed_rating(text):
    ratings = parse(text)
    if type(ratings) is not dict or set(ratings) != {"a", "b"}:
        raise ValueError("expected both product slots")
    for slot in ratings.values():
        if type(slot) is not dict or set(slot) != OUTPUT_FIELDS or type(slot["reason"]) is not str:
            raise ValueError("unexpected rating fields")
        numbers = [slot[key] for key in LABELS]
        if any(type(value) is not int or not 0 <= value <= 100 for value in numbers) or sum(numbers) != 100:
            raise ValueError("percentages are invalid")
    return ratings


def read_responses(response_bytes, expected, parse_text=parsed_rating):
    ratings = {}
    failures = {}
    unexpected = 0
    duplicate = 0
    malformed_envelopes = 0
    seen = set()
    for line in response_bytes.splitlines():
        try:
            row = parse(line)
            identity = row["id"]
            status = row["status"]
            if type(identity) is not str or type(status) is not str:
                raise ValueError("invalid response identity or status")
        except (ValueError, TypeError, KeyError):
            malformed_envelopes += 1
            continue
        if identity not in expected:
            unexpected += 1
            continue
        if identity in seen:
            duplicate += 1
            ratings.pop(identity, None)
            failures[identity] = "duplicate"
            continue
        seen.add(identity)
        if status != "completed":
            failures[identity] = status if status in {"refused", "incomplete", "failed", "cancelled", "expired"} else "other_failure"
            continue
        try:
            ratings[identity] = parse_text(row["text"])
        except (ValueError, TypeError, KeyError):
            failures[identity] = "malformed"
    failures.update({identity: "missing" for identity in expected - seen})
    invalid_stream = unexpected + duplicate + malformed_envelopes
    return ratings, failures, {
        "responses_expected": len(expected), "valid_completions": len(ratings),
        "failures_by_status": dict(Counter(failures.values())), "unexpected": unexpected,
        "duplicate": duplicate, "malformed_envelopes": malformed_envelopes,
        "stream_valid": invalid_stream == 0,
    }


def selected_view(view, ratings):
    roles = {view[slot]: ratings[slot] for slot in ("a", "b")}
    after = roles["after"]
    risk = roles["before"]["exact"] * (after["complement"] + after["irrelevant"])
    choices = tuple(max(LABELS, key=roles[role].get) for role in ("before", "after"))
    return risk, choices


def case_record(case, ratings):
    views = [selected_view(view, ratings[view["id"]]) for view in case["views"]]
    risks = [view[0] for view in views]
    return {
        "case": case["case"], "query_id": case["query_id"], "product_ids": case["products"],
        "risk_floor": min(risks), "view_risks": risks, "orientation_label_disagreement": views[0][1] != views[1][1],
        "transition": case["labels"]["before"] + case["labels"]["after"],
        "tiebreak": case["tie"],
    }


def metrics(records, losses, gains):
    catches = sum(record["transition"] in losses for record in records)
    return {
        "inspections": len(records), "priority_losses_found": catches,
        "non_target_inspections": len(records) - catches,
        "reverse_flags": sum(record["transition"] in gains for record in records),
    }


def validate_inputs(manifest, requests_bytes, pilot):
    key = "format_check_sha256" if pilot else "requests_sha256"
    if sha(requests_bytes) != manifest[key]:
        raise ValueError("request bytes differ from the locally frozen manifest")
    cases = manifest["cases"][:10] if pilot else manifest["cases"]
    ids = [view["id"] for case in cases for view in case["views"]]
    actual = [parse(line)["id"] for line in requests_bytes.splitlines()]
    if len(actual) != len(set(actual)) or ids != actual:
        raise ValueError("request IDs or adjacent pair order differ from the frozen assignments")
    if any(
        len(case["views"]) != 2
        or {case["views"][0][slot] for slot in ("a", "b")} != {"before", "after"}
        or case["views"][0]["a"] != case["views"][1]["b"]
        or case["views"][0]["b"] != case["views"][1]["a"]
        for case in cases
    ):
        raise ValueError("assignment has an invalid reversal")
    return cases, set(ids)


def score(manifest, requests_bytes, response_bytes, pilot):
    cases, expected = validate_inputs(manifest, requests_bytes, pilot)
    ratings, failures, coverage = read_responses(response_bytes, expected)
    completed = [case for case in cases if all(view["id"] in ratings for view in case["views"])]
    coverage.update(pairs_expected=len(cases), pairs_complete=len(completed))
    result = {
        "schema": VERSION, "study": manifest["study"], "requests_sha256": sha(requests_bytes),
        "responses_sha256": sha(response_bytes), "source_sha256": manifest["source_sha256"],
        "coverage": coverage, "failures": [{"id": key, "status": value} for key, value in sorted(failures.items())],
    }
    complete = coverage["stream_valid"] and len(ratings) == len(expected)
    if pilot or not complete:
        status = "format_verified" if complete else "withheld"
        return {**result, "status": status}
    rows = sorted(
        (case_record(case, ratings) for case in completed),
        key=lambda case: (-case["risk_floor"], case["tiebreak"]),
    )
    top = rows[:20]
    queue = [row["case"] for row in top]
    summary = metrics(top, PRIORITY, REVERSE)
    narrow = metrics(top, {"EI"}, {"IE"})
    return {
        **result, "status": "scored",
        "recommend_second_trial": summary["priority_losses_found"] >= 5 and summary["reverse_flags"] == 0,
        "priority": summary, "irrelevant_only": narrow,
        "sample": manifest["sample_counts"], "python_controls": manifest["controls"],
        "frozen_queue_ids": queue, "frozen_queue_sha256": sha(json_line(queue)),
        "priority_missed": [row for row in rows[20:] if row["transition"] in PRIORITY],
        "highest_ranked_non_target": next((row for row in top if row["transition"] not in PRIORITY), None),
        "highest_ranked_reverse_flag": next((row for row in top if row["transition"] in REVERSE), None),
        "view_disagreement_pairs": sum(row["orientation_label_disagreement"] for row in rows),
        "view_risk_max_abs_difference": max(abs(row["view_risks"][0] - row["view_risks"][1]) for row in rows),
        "rows": rows,
    }


def regrade(previous_bytes, expected_sha, result):
    if sha(previous_bytes) != expected_sha:
        raise ValueError("saved grade digest mismatch")
    previous = parse(previous_bytes)
    if result["status"] != "scored" or previous != result:
        raise ValueError("saved grade or original queue differs from the replay")
    return {
        "schema": VERSION, "status": "regraded", "study": result["study"],
        "scorer_version": VERSION, "responses_sha256": result["responses_sha256"],
        "requests_sha256": result["requests_sha256"], "manifest_sha256": result["manifest_sha256"],
        "prior_score_sha256": expected_sha, "rule": "irrelevant",
        "frozen_queue_ids": result["frozen_queue_ids"], "frozen_queue_sha256": result["frozen_queue_sha256"],
        "coverage": result["coverage"], "irrelevant_only": result["irrelevant_only"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("requests", type=Path)
    parser.add_argument("responses", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--format-check", action="store_true")
    parser.add_argument("--regrade-from", type=Path)
    parser.add_argument("--score-sha256")
    args = parser.parse_args()
    if bool(args.regrade_from) != bool(args.score_sha256) or (args.format_check and args.regrade_from):
        parser.error("regrade requires an original score and its trusted digest")
    manifest = args.manifest.read_bytes()
    if sha(manifest) != args.manifest_sha256:
        parser.error("private manifest digest mismatch")
    try:
        result = score(parse(manifest), args.requests.read_bytes(), args.responses.read_bytes(), args.format_check)
        result["manifest_sha256"] = sha(manifest)
        if args.regrade_from:
            result = regrade(args.regrade_from.read_bytes(), args.score_sha256, result)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(json_line({"schema": VERSION, "status": "withheld", "error": str(error)}).decode(), end="")
        return 1
    print(json_line(result).decode(), end="")
    return int(result["status"] == "withheld")


if __name__ == "__main__":
    raise SystemExit(main())
