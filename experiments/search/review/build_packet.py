"""Build the compact historical packet from the matched US run."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "runtime"))
from search_review import FIELDS, PACKET_SCHEMA, canonical, sha

CASE_IDS = {31889, 80253, 91984}
RAW_SHA = "cda2f4c55ec4c6077eb0c305dbf766c73b3d90b407676ab8ac39a41517e133b9"
RUN_ID = "esci-us-heldout-20261208"


def build(rows, receipt):
    pin = json.loads(receipt.read_bytes())
    if not pin["accepted"] or pin["local_rows_sha256"] != RAW_SHA or pin["remote_rows_sha256"] != RAW_SHA:
        raise ValueError("US historical attempt did not match the pinned receipts")
    digest = hashlib.sha256()
    transitions = []
    cases = []
    unique_ids = set()
    pair_count = 0
    with gzip.open(rows, "rb") as source:
        for line in source:
            digest.update(line)
            row = json.loads(line)
            query_id = row["query_id"]
            if row["locale"] != "us" or row["run_id"] != RUN_ID or query_id in unique_ids:
                raise ValueError("historical source identity changed")
            unique_ids.add(query_id)
            pair_count += row["candidate_count"]
            before = row["rankings"]["baseline"]["top"][0]
            after = row["rankings"]["attributes"]["top"][0]
            if before["product_id"] == after["product_id"]:
                continue
            if query_id in CASE_IDS:
                cases.append({
                    "id": f"us:{query_id}", "query": row["query"], "offset": len(transitions),
                    "before": {key: before[key] for key in FIELDS}, "after": {key: after[key] for key in FIELDS},
                })
            transitions.append(before["label"] + after["label"])
    if (digest.hexdigest() != RAW_SHA or (len(unique_ids), pair_count, len(transitions), len(cases))
            != (8956, 181701, 1455, 3)):
        raise ValueError("historical digest or coverage differs")
    counts = Counter(transitions)
    if tuple(counts[key] for key in ("EI", "EC", "IE", "CE")) != (80, 27, 75, 39):
        raise ValueError("historical priority transition counts changed")
    return {
        "schema": PACKET_SCHEMA, "kind": "historical", "run_id": RUN_ID, "source_rows_sha256": RAW_SHA,
        "queries": len(unique_ids), "judged_pairs": pair_count, "transition_codes": "".join(transitions),
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    packet = canonical(build(args.rows, args.receipt))
    with args.output.open("xb") as file:
        file.write(packet)
    print(sha(packet))


if __name__ == "__main__":
    main()
