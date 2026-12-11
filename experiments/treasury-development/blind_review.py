"""Anonymize case answers, then reconcile independent reader verdicts and score offline."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import secrets

from grade import grade, reference
from public_tasks import question


GUIDE = """Rate the submitted answer against each named factual proposition for its case. Consider the whole answer, including clearly labelled numbers and equations. Equivalent professional wording earns credit. A list of unrelated citations or bare numbers does not alone explain a relationship. For every opaque answer ID return {"predicates": {each named proposition: true or false}, "material_contradiction": true or false, "reason": "brief checkable source-based reason"}. A material contradiction is a substantive false or unsupported claim, including an incorrect conclusion, asserted source relationship or invented cause. A missing proposition alone is an omission; report it with a false predicate. Mere rounding or numeric mistakes belong in N unless the answer also asserts a false explanation; do not conflate N and X. Mark absent answers with false predicates and no contradiction. Optional field "defensible_alternative" may record an unusual but defensible interpretation or evidence citation a strict numeric/citation check could penalize. Do not infer reads, reasoning or treatment from an answer. Return a JSON object keyed by opaque answer ID; record your own ratings before seeing another reader’s."""


def load(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )


def digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False, ensure_ascii=False).encode()
    ).hexdigest()


def validated(records):
    if not isinstance(records, list) or not records:
        raise ValueError("A nonempty list of case records is required")
    by_id = {r["id"]: r for r in records}
    if len(by_id) != len(records) or any(
        not isinstance(k, str) or not k for k in by_id
    ):
        raise ValueError("Case output IDs must be distinct nonempty strings")
    for r in records:
        if type(r["gross_claim"]) is not bool:
            raise ValueError("Every record must declare a Boolean gross_claim")
        if "answer" not in r:
            raise ValueError("Set answer to null for a missing output")
    return by_id


def projected_answer(raw):
    if isinstance(raw, dict):
        # Strip transport metadata and evaluation-only identifiers from the blind package.
        return {k: raw[k] for k in ("numbers", "evidence", "explanation") if k in raw}
    return raw


def export(records, folder):
    folder.mkdir(parents=True, exist_ok=False)
    by_id = validated(records)
    keys = sorted(by_id)
    secrets.SystemRandom().shuffle(keys)
    answers = []
    cases = {}
    mapping = {}
    for key in keys:
        record = by_id[key]
        packet = record["packet"]
        flag = record["gross_claim"]
        ref = reference(packet, flag)
        case_id = digest([packet, flag if ref["task"] == 5 else None])[:14]
        if case_id not in cases:
            cases[case_id] = {
                "date": ref["case_date"],
                "task": ref["task"],
                "question": question(packet, flag),
                "rubric": ref["rubric"],
                "cells": ref["available"],
                "notes": ref["notes"],
            }
        opaque = secrets.token_hex(7)
        if opaque in mapping:
            raise RuntimeError("Opaque ID collision; rerun export in a new directory")
        mapping[opaque] = key
        answers.append(
            {
                "id": opaque,
                "case": case_id,
                "answer": projected_answer(record["answer"]),
            }
        )
    blind = {"guide": GUIDE, "cases": cases, "answers": answers}
    write(folder / "reader-packet.json", blind)
    write(
        folder / "blind-map.json",
        {
            "records_sha256": digest(records),
            "reader_packet_sha256": digest(blind),
            "mapping": mapping,
        },
    )


def decision(ref, rating):
    if (
        not isinstance(rating, dict)
        or not isinstance(rating.get("reason"), str)
        or not rating["reason"].strip()
    ):
        raise ValueError(
            "A short public source-grounded reason is required for each verdict"
        )
    # Same validator used by the isolated worker and the independent controller.
    grade(ref, {}, rating)
    return {
        **rating["predicates"],
        "material_contradiction": rating["material_contradiction"],
    }


def apply(records, folder, reader1, reader2, adjudication=None):
    by_id = validated(records)
    private = load(folder / "blind-map.json")
    blind = load(folder / "reader-packet.json")
    if private["records_sha256"] != digest(records) or private[
        "reader_packet_sha256"
    ] != digest(blind):
        raise ValueError("Case outputs or blinded package changed after export")
    mapping = private["mapping"]
    required = set(mapping)
    if set(mapping.values()) != set(by_id) or len(mapping) != len(by_id):
        raise ValueError("Blind-map coverage mismatch")
    if set(reader1) != required or set(reader2) != required:
        raise ValueError(
            "Both blind readers must cover every and only frozen output ID"
        )
    decisions = {}
    disputes = {}
    counts = Counter()
    blind_answers = {a["id"]: a for a in blind["answers"]}
    for opaque, key in mapping.items():
        rec = by_id[key]
        ref = reference(rec["packet"], rec["gross_claim"])
        item = blind_answers[opaque]
        if (
            item["answer"] != projected_answer(rec["answer"])
            or ref["rubric"] != blind["cases"][item["case"]]["rubric"]
        ):
            raise ValueError("Blind-map content mismatch")
        d1 = decision(ref, reader1[opaque])
        d2 = decision(ref, reader2[opaque])
        flags = [k for k in d1 if d1[k] != d2[k]]
        counts["component_decisions"] += len(d1)
        counts["component_agreements"] += len(d1) - len(flags)
        if flags:
            disputes[opaque] = flags
        decisions[opaque] = ref
    if adjudication is not None and set(adjudication) != set(disputes):
        raise ValueError(
            "Adjudication must cover exactly the opaque IDs with discordant factual verdicts"
        )
    scores = []
    for opaque, ref in decisions.items():
        key = mapping[opaque]
        record = by_id[key]
        reader = reader1[opaque]
        if opaque in disputes:
            reader = None if adjudication is None else adjudication[opaque]
        if reader is not None:
            decision(ref, reader)
        row = grade(ref, record["answer"], reader)
        row.update(
            id=key,
            opaque_id=opaque,
            task=ref["task"],
            case_date=ref["case_date"],
            numeric_correct=sum(row["numeric"].values()),
            numeric_total=len(row["numeric"]),
            evidence_correct=sum(row["evidence"].values()),
            evidence_total=len(row["evidence"]),
            explanation_correct=None
            if row["explanation"] is None
            else sum(row["explanation"].values()),
            explanation_total=len(ref["rubric"]),
            answer_missing=record["answer"] is None,
            technical_failure=record.get("technical_failure"),
            reader_reasons=[reader1[opaque]["reason"], reader2[opaque]["reason"]],
            adjudication_reason=None
            if opaque not in disputes or reader is None
            else reader["reason"],
            defensible_alternatives=[
                r["defensible_alternative"]
                for r in (reader1[opaque], reader2[opaque])
                if r.get("defensible_alternative")
            ],
        )
        scores.append(row)
    return {
        "records_sha256": digest(records),
        "reader_packet_sha256": digest(blind),
        "input_count": len(records),
        "resolved": not disputes or adjudication is not None,
        "reader_agreement": {
            "whole_output_agreements": len(records) - len(disputes),
            "whole_output_total": len(records),
            **dict(counts),
        },
        "discordant_ids": disputes,
        "scores": sorted(scores, key=lambda r: r["id"]),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="operation", required=True)
    for op in ("export", "apply"):
        cmd = subs.add_parser(op)
        cmd.add_argument("input", type=Path)
        cmd.add_argument("directory", type=Path)
        if op == "apply":
            cmd.add_argument("reader1", type=Path)
            cmd.add_argument("reader2", type=Path)
            cmd.add_argument("--adjudication", type=Path)
            cmd.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    records = load(a.input)
    if a.operation == "export":
        export(records, a.directory)
    else:
        output = apply(
            records,
            a.directory,
            load(a.reader1),
            load(a.reader2),
            None if a.adjudication is None else load(a.adjudication),
        )
        write(a.output, output)
        print(
            json.dumps(
                {
                    "records": output["input_count"],
                    "resolved": output["resolved"],
                    "discordant_ids": output["discordant_ids"],
                    "reader_agreement": output["reader_agreement"],
                }
            )
        )


if __name__ == "__main__":
    main()
