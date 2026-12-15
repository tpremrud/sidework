"""Reproduce deterministic controls and replay October/masked-day grader fixtures."""

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


DAYS = ("2024-06-12", "2025-04-16", "MASKED-DAY")
TRAIN = "2024-10-08"
FLAGS = ("numeric_pass", "evidence_pass", "explanation_pass", "full")


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def summarize(scores):
    result = {"cases": len(scores)}
    for component in ("numeric", "evidence"):
        result[component] = {
            "case_passes": sum(s[component + "_pass"] for s in scores),
            "items_passed": sum(sum(s[component].values()) for s in scores),
            "items_total": sum(len(s[component]) for s in scores),
        }
    result["joint_numeric_evidence_case_passes"] = sum(
        s["numeric_pass"] and s["evidence_pass"] for s in scores
    )
    result["invalid_citations"] = sum(s["invalid_citation_count"] for s in scores)
    result["semantic_reviews"] = 0
    result["full_passes"] = None
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("packets", "controls", "grader", "preflight", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args()
    from_grade = str(args.grader.resolve())
    sys.path[:0] = [from_grade, str(args.controls.resolve())]
    from grade import grade, reference
    from validate_grader import check
    from controls import generate

    saved = args.controls / "results"
    hashes = read(saved / "packet-sha256.json")
    answers = {arm: read(saved / (arm + ".json")) for arm in ("arithmetic", "copy")}
    with TemporaryDirectory(dir=args.out.parent) as temp:
        generate(args.packets, Path(temp), gross_dev=1)
        for name in (*answers, "packet-sha256"):
            path = name + ".json"
            assert (Path(temp) / path).read_bytes() == (saved / path).read_bytes()

    def packet(day, task):
        return read(args.packets / day / f"task-{task}.json")

    scores = {arm: {} for arm in answers}
    for i, day in enumerate(DAYS, start=1):
        for task in ((4,) if i == 3 else range(1, 6)):
            key = "diagnostic-t4" if i == 3 else f"dev{i}-t{task}"
            assert digest(args.packets / day / f"task-{task}.json") == hashes[key]
            ref = reference(packet(day, task), gross_claim=(i == 1))
            for arm, results in answers.items():
                score = grade(ref, results[key])
                assert score["full"] is None and score["explanation_pass"] is None
                scores[arm][key] = score
    aggregates = {
        arm: {
            scope: summarize([s for k, s in rows.items() if k.startswith(prefix)])
            for scope, prefix in (("real", "dev"), ("synthetic_only", "diagnostic"))
        }
        for arm, rows in scores.items()
    }

    author = check(args.packets)
    oct_rows = {r["id"]: r["cells"]["today"] for r in packet(TRAIN, 1)["rows"]}
    independently_rebuilt = {
        "cash_change": oct_rows["I_CLOSE"] - oct_rows["I_OPEN"],
        "financing": oct_rows["II_ISS"] - oct_rows["II_RED"],
        "nondebt": oct_rows["II_DEP"] - oct_rows["II_WD"],
    }
    independently_rebuilt["residual"] = (
        independently_rebuilt["cash_change"]
        - independently_rebuilt["financing"]
        - independently_rebuilt["nondebt"]
    )
    assert independently_rebuilt == {"cash_change": 9674, "financing": 17783, "nondebt": -8108, "residual": -1}

    previous = read(args.preflight / "result.json")["independent_controls"]
    fixed = {
        "Accounting negative, signed whole-million string",
        "Currency-prefix string representing the exact whole-million amount",
    }
    replayed = []
    for trial in previous:
        meta = trial["reference"]
        assert meta["day"] in (TRAIN, "MASKED-DAY")
        ref = reference(packet(meta["day"], meta["task"]), meta["gross_claim"])
        score = grade(ref, trial["input"], trial["independent_semantic_labels"])
        old = [trial["scored"][f] for f in FLAGS]
        observed = [score[f] for f in FLAGS]
        assert observed == ([True] * 4 if trial["label"] in fixed else old)
        replayed.append({"name": trial["label"], "prior": old, "now": observed})
    assert len(replayed) == 22 and fixed <= {r["name"] for r in replayed}
    assert sum(r["prior"] != r["now"] for r in replayed) == 2

    scale = read(args.preflight / "scale-check.json")
    expected = [(False, False), (True, True), (False, True)]
    rechecks = []
    training = reference(packet(TRAIN, 1))
    assert len(scale) == len(expected)
    for raw, pair in zip(scale, expected):
        response = deepcopy(previous[0]["input"])
        response["numbers"]["cash_change"] = raw["numeric_text"]
        next(c for c in response["evidence"] if c["row"] == "II_ISS")["value"] = raw["citation_text"]
        result = grade(training, response)
        assert (result["numeric_pass"], result["evidence_pass"]) == pair
        rechecks.append({
            "numbers_input": raw["numeric_text"], "citation_input": raw["citation_text"],
            "prior_NE": [raw["numeric_pass"], raw["evidence_pass"]], "now_NE": list(pair),
        })

    # Replay the default JSON number decoder used by the score reader on a raw token.
    raw_token = "9674.0000000000000000000000001"
    response = deepcopy(previous[0]["input"])
    response["numbers"]["cash_change"] = json.loads(raw_token)
    float_case = {
        "raw_JSON_token": raw_token,
        "decoded_value": response["numbers"]["cash_change"],
        "numeric_pass": grade(training, response)["numeric_pass"],
    }
    source = {
        "grade.py": digest(args.grader / "grade.py"),
        "validate_grader.py": digest(args.grader / "validate_grader.py"),
        "controls.py": digest(args.controls / "controls.py"),
        "prior_challenges": digest(args.preflight / "result.json"),
        "prior_scale_cases": digest(args.preflight / "scale-check.json"),
    }
    result = {
        "hashes": source,
        "control_packets": hashes,
        "regenerated_controls_byte_identical": True,
        "control_summary": aggregates,
        "control_case_scores": scores,
        "October_rebuild_inputs": {k: oct_rows[k] for k in ("I_CLOSE","I_OPEN","II_ISS","II_RED","II_DEP","II_WD")},
        "October_rebuild_result": independently_rebuilt,
        "author_checks_passed": len(author["checks"]),
        "previous_independent_challenges_flags": FLAGS,
        "previous_independent_challenges": replayed,
        "scale_rechecks": rechecks,
        "JSON_precision_challenge": float_case,
    }
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(json.dumps(aggregates, indent=2))


if __name__ == "__main__":
    main()
