"""Score expanded evaluation attempts, with a standalone read-only verifier."""

import argparse
from collections import defaultdict
from copy import deepcopy
import gzip
import json
from math import isclose
from pathlib import Path

from evaluate import by_id, evaluate_variant, get_cases, publish, summarize
from expanded_policies import PRIOR, predict
from prepare import digest, json_bytes, load_lines


METRIC = {"wdc": "f1", "squad": "token_f1", "bfcl": "accuracy"}
VARIANTS = ("baseline", "prior", "winner")
TOKEN_F1_TOLERANCE = 1e-14


def compare_reports(observed, expected):
    """Accept runtime-dependent summation rounding only for aggregate token F1."""
    observed, expected = deepcopy(observed), deepcopy(expected)
    delta = 0.0
    for variant in VARIANTS:
        key = f"squad-{variant}"
        actual = observed["variants"][key].pop("token_f1")
        local = expected["variants"][key].pop("token_f1")
        if not isclose(actual, local, rel_tol=0.0, abs_tol=TOKEN_F1_TOLERANCE):
            raise ValueError(f"Token F1 differs for {key}")
        delta = max(delta, abs(actual - local))
    if observed != expected:
        raise ValueError("Mismatch outside aggregate SQuAD token F1")
    return delta


def load_inputs(bundle, inference_path=None):
    grouped = defaultdict(list)
    for case in get_cases(bundle):
        grouped[case["suite"]].append(case)
    inference = {}
    if inference_path:
        inference = by_id(json.loads(inference_path.read_bytes())["outputs"])
        expected = {case["id"] for case in grouped["squad"]}
        if set(inference) != expected:
            raise ValueError("Inference IDs do not match the pinned SQuAD case IDs")
    return grouped, inference


def prediction_rows(cases, variant, policy, inference, omitted=None):
    return [
        row for case in cases if case["id"] != omitted
        if (row := predict(case, variant, policy, inference)) is not None
    ]


def development_metric(bundle, inference_path, suite, variant, policy, detail):
    grouped, inference = load_inputs(bundle, inference_path)
    cases = grouped[suite]
    if {case["split"] for rows in grouped.values() for case in rows} != {"development"}:
        raise ValueError("Selection only accepts a development bundle")
    rows = evaluate_variant(bundle, cases, prediction_rows(cases, variant, policy, inference))
    report = summarize(suite, rows)
    if detail:
        report_path = detail.with_suffix(".json")
        report_path.write_bytes(json_bytes(report))
        detail.write_bytes(gzip.compress(b"".join(map(json_bytes, rows)), mtime=0))
    return report[METRIC[suite]]


def write_run(bundle, inference_path, freeze_path, attempt, omit):
    frozen = json.loads(freeze_path.read_bytes())
    grouped, inference = load_inputs(bundle, inference_path)
    if frozen["holdout_cases_sha256"] != digest((bundle / "cases.jsonl").read_bytes()):
        raise ValueError("Holdout does not match the digest declared before tuning")
    if frozen["policies_sha256"] != digest(Path(__file__).with_name("expanded_policies.py").read_bytes()):
        raise ValueError("Prediction policy differs from the pre-holdout freeze")
    if {case["split"] for rows in grouped.values() for case in rows} != {"holdout"}:
        raise ValueError("Final attempt requires a sealed holdout")
    omitted = next(case["id"] for case in grouped["squad"] if not case["gold"]) if omit else None
    attempt.mkdir()
    hashes = {}
    for suite, cases in grouped.items():
        for variant in VARIANTS:
            policy = frozen["winners"][suite] if variant == "winner" else PRIOR[suite]
            omit_id = omitted if suite == "squad" and variant == "baseline" else None
            rows = prediction_rows(cases, variant, policy, inference, omitted=omit_id)
            name = f"{suite}-{variant}.jsonl.gz"
            payload = gzip.compress(b"".join(map(json_bytes, rows)), mtime=0)
            publish(attempt / name, payload)
            hashes[name] = digest(payload)
    publish(attempt / "manifest.json", json_bytes({
        "schema": 1, "attempt": attempt.name, "files": hashes, "omitted_id": omitted,
        "sources_sha256": digest((bundle / "sources.json").read_bytes()),
        "freeze_sha256": digest(freeze_path.read_bytes()),
        "stored_inference_sha256": digest(inference_path.read_bytes()),
    }))


def verify(bundle, freeze_path, attempt, details=None):
    grouped, _ = load_inputs(bundle)
    manifest = (attempt / "manifest.json").read_bytes()
    parsed = json.loads(manifest)
    if parsed["schema"] != 1 or parsed["attempt"] != attempt.name:
        raise ValueError("Attempt identity mismatch")
    if parsed["sources_sha256"] != digest((bundle / "sources.json").read_bytes()):
        raise ValueError("Source inventory digest mismatch")
    if parsed["freeze_sha256"] != digest(freeze_path.read_bytes()):
        raise ValueError("Selection freeze digest mismatch")
    selected = json.loads(freeze_path.read_bytes())
    if selected["holdout_cases_sha256"] != digest((bundle / "cases.jsonl").read_bytes()):
        raise ValueError("Holdout digest differs from the selection freeze")
    if selected["policies_sha256"] != digest(Path(__file__).with_name("expanded_policies.py").read_bytes()):
        raise ValueError("Policy bytes differ from the selection freeze")
    if details:
        details.mkdir()
    reports = {}
    for suite, cases in grouped.items():
        for variant in VARIANTS:
            key = f"{suite}-{variant}"
            filename = f"{key}.jsonl.gz"
            payload = (attempt / filename).read_bytes()
            if digest(payload) != parsed["files"][filename]:
                raise ValueError(f"Output digest mismatch: {filename}")
            rows = evaluate_variant(bundle, cases, load_lines(gzip.decompress(payload)))
            reports[key] = summarize(suite, rows)
            if details:
                (details / filename).write_bytes(gzip.compress(b"".join(map(json_bytes, rows)), mtime=0))
    return {"attempt": attempt.name, "manifest_sha256": digest(manifest),
            "stored_inference_sha256": parsed["stored_inference_sha256"],
            "variants": reports}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    action = parser.add_subparsers(dest="action", required=True)
    measure = action.add_parser("measure")
    measure.add_argument("bundle", type=Path)
    measure.add_argument("inference", type=Path)
    measure.add_argument("suite", choices=tuple(METRIC))
    measure.add_argument("variant", choices=VARIANTS)
    measure.add_argument("policy", type=Path)
    measure.add_argument("--details", type=Path)
    run = action.add_parser("run")
    verify_cli = action.add_parser("verify")
    for p in (run, verify_cli):
        p.add_argument("bundle", type=Path)
        p.add_argument("freeze", type=Path)
        p.add_argument("attempt", type=Path)
    run.add_argument("inference", type=Path)
    run.add_argument("--omit", action="store_true")
    verify_cli.add_argument("--details", type=Path)
    args = parser.parse_args()
    if args.action == "measure":
        metric = development_metric(args.bundle, args.inference, args.suite, args.variant,
                                    json.loads(args.policy.read_bytes()), args.details)
        print(metric if metric is not None else 0.0)
    elif args.action == "run":
        write_run(args.bundle, args.inference, args.freeze, args.attempt, args.omit)
    else:
        print(json_bytes(verify(args.bundle, args.freeze, args.attempt, args.details)).decode(), end="")
