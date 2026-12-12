"""Recount one predeclared quarantined pair without changing the strict study verdict."""

import argparse
from pathlib import Path

from prepare_study import json_line, sha
from score_study import (
    case_record, metrics, parse, read_responses, score, selected_view, validate_inputs,
)

RULES = {"priority": ({"EC", "EI"}, {"CE", "IE"}), "irrelevant": ({"EI"}, {"IE"})}


def key(row):
    return -row["risk_floor"], row["tiebreak"]


def study_case(case, request_map, risk, inspection):
    view = case["views"][0]
    context = parse(request_map[view["id"]]["input"].split("\n\n", 1)[1])
    products = {}
    for slot in ("a", "b"):
        role = view[slot]
        products[role] = {
            **context[slot], "product_id": case["products"][role], "label": case["labels"][role],
        }
    return {
        "id": case["case"], "query_id": case["query_id"], "query": context["query"],
        **products, "transition": case["labels"]["before"] + case["labels"]["after"],
        "risk_floor": risk, "inspection": inspection,
    }


def summarize(ordered):
    return {rule: metrics(ordered, losses, gains) for rule, (losses, gains) in RULES.items()}


def diagnostic(manifest_bytes, requests, responses, quarantine):
    manifest = parse(manifest_bytes)
    strict = score(manifest, requests, responses, False)
    strict["manifest_sha256"] = sha(manifest_bytes)
    cases, expected = validate_inputs(manifest, requests, False)
    quarantined, = (case for case in cases if case["case"] == quarantine)
    good_view, bad_view = quarantined["views"]
    ratings, failures, coverage = read_responses(responses, expected)
    if (strict["status"] != "withheld" or not coverage["stream_valid"]
            or len(cases) != 200 or failures != {bad_view["id"]: "malformed"}):
        raise ValueError("primary result differs from the preregistered single missing orientation")
    raw, = (row for row in map(parse, responses.splitlines()) if row["id"] == bad_view["id"])
    bad = parse(raw["text"])
    sums = {slot: sum(bad[slot][key] for key in ("exact", "substitute", "complement", "irrelevant"))
            for slot in ("a", "b")}
    if raw["status"] != "completed" or sorted(sums.values()) != [100, 102]:
        raise ValueError("actual malformed record differs from the frozen sum check")
    ranked = sorted((case_record(case, ratings) for case in cases if case is not quarantined), key=key)
    assisted = ranked[:19]
    request_map = {row["id"]: row for row in map(parse, requests.splitlines())}
    case_map = {case["case"]: case for case in cases}
    queue = [study_case(quarantined, request_map, None, "manual")]
    queue.extend(study_case(case_map[record["case"]], request_map, record["risk_floor"], "model")
                 for record in assisted)

    surviving_risk, _ = selected_view(good_view, ratings[good_view["id"]])
    endpoints = []
    for risk in (0, surviving_risk):
        original = {
            "case": quarantine, "transition": queue[0]["transition"], "tiebreak": quarantined["tie"],
            "risk_floor": risk,
        }
        hypothetical = sorted([*ranked, original], key=key)
        first = hypothetical[:20]
        ids = [row["case"] for row in first]
        endpoints.append({
            "assumed_pair_risk": risk, "quarantine_rank": hypothetical.index(original) + 1,
            "includes_quarantine": original in first, "queue_sha256": sha(json_line(ids)),
            "metrics": summarize(first),
        })
    bound = {}
    for rule in RULES:
        bound[rule] = {
            field: [min(end["metrics"][rule][field] for end in endpoints),
                    max(end["metrics"][rule][field] for end in endpoints)]
            for field in ("priority_losses_found", "reverse_flags")
        }
    cutoff = assisted[-1]["risk_floor"]
    tied = [row for row in ranked if row["risk_floor"] == cutoff]
    sample = manifest["sample_counts"]
    return {
        "schema": "sidework.search-triage.failure.v1",
        "study": manifest["study"],
        "kind": "fixture" if manifest["study"] == "offline-scripted-fixture" else "prospective",
        "status": "withheld",
        "reason": "One completed answer has percentages totaling 102.",
        "failure_id": bad_view["id"], "malformed_slot_sums": sums,
        "recommend_second_trial": False,
        "strict_coverage": strict["coverage"], "sample": sample,
        "provenance": {
            "manifest_sha256": sha(manifest_bytes), "requests_sha256": sha(requests),
            "responses_sha256": sha(responses), "strict_score_sha256": sha(json_line(strict)),
            "source_sha256": manifest["source_sha256"],
        },
        "queue": queue, "queue_sha256": sha(json_line([row["id"] for row in queue])),
        "manual_first": summarize(queue[:1]), "model_assisted": summarize(queue[1:]),
        "combined": summarize(queue),
        "bounds_original_20": bound, "endpoints_original_20": endpoints,
        "risk_ties_at_cutoff": {"score": cutoff, "total_tied": len(tied),
                                "selected_tied": sum(row["risk_floor"] == cutoff for row in assisted)},
        "python_controls": {
            name: {k: v for k, v in control.items() if k != "queue_ids"}
            for name, control in manifest["controls"].items()
        },
    }, strict


def limit_context(packet, selected):
    ids = {row["id"] for row in packet["queue"]}
    if not set(selected) <= ids or len(set(selected)) > 3:
        raise ValueError("select at most three queued contexts for the exported copy")
    public_fields = ("id", "transition", "risk_floor", "inspection")
    queue = [row if row["id"] in selected else {key: row[key] for key in public_fields}
             for row in packet["queue"]]
    return {**packet, "queue": queue}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "requests", "responses", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--responses-sha256", required=True)
    parser.add_argument("--quarantine", required=True)
    parser.add_argument("--include-context", action="append")
    args = parser.parse_args()
    manifest, requests, responses = (path.read_bytes() for path in (args.manifest, args.requests, args.responses))
    if sha(manifest) != args.manifest_sha256 or sha(responses) != args.responses_sha256:
        parser.error("diagnostic inputs differ from separately pinned evidence")
    packet, strict = diagnostic(manifest, requests, responses, args.quarantine)
    if args.include_context is not None:
        packet = limit_context(packet, args.include_context)
    data = json_line(packet)
    if len(data) > 65536:
        parser.error("compact failure packet exceeds 64 KiB")
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    (args.output / "diagnostic-packet.json").write_bytes(data)
    (args.output / "primary-withheld.json").write_bytes(json_line(strict))
    print(sha(data))


if __name__ == "__main__":
    main()
