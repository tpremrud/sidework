"""Create a compact offline projection of an accepted blind-search grade."""

import argparse
from pathlib import Path

from prepare_study import json_line, sha
from score_study import parse, score


def build(manifest_bytes, requests, responses, grade_bytes):
    manifest = parse(manifest_bytes)
    accepted = parse(grade_bytes)
    assessed = score(manifest, requests, responses, False)
    assessed["manifest_sha256"] = sha(manifest_bytes)
    if assessed["status"] != "scored" or accepted != assessed:
        raise ValueError("complete replay differs from the saved grade")

    cases = {row["case"]: row for row in manifest["cases"]}
    by_request = {row["id"]: row["input"] for row in map(parse, requests.splitlines())}
    graded = {row["case"]: row for row in assessed["rows"]}
    queue = []
    for case_id in assessed["frozen_queue_ids"]:
        case = cases[case_id]
        view = case["views"][0]
        context = parse(by_request[view["id"]].split("\n\n", 1)[1])
        products = {}
        for slot in ("a", "b"):
            role = view[slot]
            products[role] = {
                **context[slot], "product_id": case["products"][role], "label": case["labels"][role],
            }
        queue.append({
            "id": case_id, "query_id": case["query_id"], "query": context["query"],
            **products, "transition": graded[case_id]["transition"], "risk_floor": graded[case_id]["risk_floor"],
        })
    kind = "fixture" if manifest["study"] == "offline-scripted-fixture" else "prospective"
    return {
        "schema": "sidework.search-triage.packet.v1",
        "kind": kind, "study": manifest["study"], "coverage": assessed["coverage"], "sample": assessed["sample"],
        "recommend_second_trial": assessed["recommend_second_trial"],
        "queue": queue, "queue_sha256": assessed["frozen_queue_sha256"],
        "provenance": {
            **{key: assessed[key] for key in ("manifest_sha256", "requests_sha256", "responses_sha256", "source_sha256")},
            "grade_sha256": sha(grade_bytes),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "requests", "responses", "grade", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--grade-sha256", required=True)
    args = parser.parse_args()
    manifest = args.manifest.read_bytes()
    grade = args.grade.read_bytes()
    if sha(manifest) != args.manifest_sha256 or sha(grade) != args.grade_sha256:
        parser.error("trusted manifest or grade digest differs")
    packet = json_line(build(manifest, args.requests.read_bytes(), args.responses.read_bytes(), grade))
    if len(packet) > 65536:
        parser.error("compact study packet exceeds 64 KiB")
    with args.output.open("xb") as stream:
        stream.write(packet)
    print(sha(packet))


if __name__ == "__main__":
    main()
