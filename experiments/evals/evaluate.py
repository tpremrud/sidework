"""Produce eval attempts and independently score their saved predictions."""

import argparse
import ast
from collections import Counter
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace

from prepare import digest, json_bytes, load_lines


VARIANTS = {
    "wdc": ("title-equality", "title-overlap"),
    "squad": ("always-abstain", "tinyroberta"),
    "bfcl": ("first-tool", "keyword-tool"),
}
STATUSES = ("scored", "missing", "error", "timeout")


@lru_cache
def squad_scorer(bundle):
    path = bundle / "vendor" / "evaluate-v2.0.py"
    original = ast.parse(path.read_bytes())
    # Run the upstream functions directly. NumPy is only used by optional plots.
    selected = {"normalize_answer", "get_tokens", "compute_exact", "compute_f1"}
    body = ast.parse("import collections, re, string").body
    body.extend(node for node in original.body if isinstance(node, ast.FunctionDef) and node.name in selected)
    namespace = {}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


@lru_cache
def bfcl_scorer(bundle):
    # The wheel eagerly loads provider modules via model_config. These predictions
    # already use native tool names, so the only required model flag is false.
    config = ModuleType("bfcl_eval.constants.model_config")
    config.MODEL_CONFIG_MAPPING = {"sidework": SimpleNamespace(underscore_to_dot=False)}
    sys.modules[config.__name__] = config
    sys.path.insert(0, str(bundle / "vendor"))
    from bfcl_eval.constants.enums import Language
    from bfcl_eval.eval_checker.ast_eval.ast_checker import ast_checker
    return ast_checker, Language.PYTHON


def tokens(value):
    return set(re.findall(r"[^\W_]+", (value or "").casefold()))


def overlap(left, right):
    union = left | right
    return len(left & right) / len(union) if union else 0


def title_overlap(case, threshold):
    return int(overlap(*map(tokens, case["input"])) >= threshold)


def tool_prediction(inputs, candidate):
    question = inputs["question"]
    tools = inputs["tools"]
    if not candidate:
        return [{tools[0]["name"]: {}}]
    question_tokens = tokens(question)
    tool = max(tools, key=lambda tool: overlap(
        question_tokens, tokens(tool["name"].replace("_", " ") + " " + tool["description"])))
    numbers = iter(re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])", question))
    strings = iter(re.findall(r'["“]([^"”]+)["”]', question))
    args = {}
    properties = tool["parameters"]["properties"]
    for name in tool["parameters"]["required"]:
        kind = properties[name]["type"]
        if kind == "integer":
            value = next(numbers, "").split(".", 1)[0]
            if value:
                args[name] = int(value)
        elif kind in {"float", "number"}:
            value = next(numbers, "")
            if value:
                args[name] = float(value)
        elif kind == "string":
            value = next(strings, "")
            if value:
                args[name] = value
    return [{tool["name"]: args}]


def score(bundle, case, prediction):
    if case["suite"] == "wdc":
        if type(prediction) is not int or prediction not in (0, 1):
            raise ValueError("WDC prediction must be a binary integer")
        return {"correct": prediction == case["gold"]}
    if case["suite"] == "squad":
        if not isinstance(prediction, str):
            raise ValueError("SQuAD prediction must be a string")
        scorer = squad_scorer(bundle)
        gold = [answer for answer in case["gold"] if scorer["normalize_answer"](answer)] or [""]
        exact = max(scorer["compute_exact"](answer, prediction) for answer in gold)
        f1 = max(scorer["compute_f1"](answer, prediction) for answer in gold)
        return {"correct": bool(exact), "exact": exact, "token_f1": f1,
                "abstained": prediction == "", "answerable": bool(case["gold"])}
    if not isinstance(prediction, list):
        raise ValueError("BFCL prediction must contain decoded tool calls")
    checker, language = bfcl_scorer(bundle)
    result = checker(case["input"]["tools"], prediction, case["gold"], language, "multiple", "sidework")
    return {"correct": result["valid"], "checker": result}


def ratio(top, bottom):
    return top / bottom if bottom else None


def matching_metrics(rows):
    confusion = Counter((row["gold"], row["prediction"]) for row in rows)
    tp, fp, fn, tn = (confusion[key] for key in [(1, 1), (0, 1), (1, 0), (0, 0)])
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn)}


def by_id(rows):
    output = {}
    for row in rows:
        if row["id"] in output:
            raise ValueError(f"Duplicate ID {row['id']}")
        output[row["id"]] = row
    return output


def get_cases(bundle):
    case_data = (bundle / "cases.jsonl").read_bytes()
    sources = json.loads((bundle / "sources.json").read_bytes())
    if digest(case_data) != sources["cases_sha256"]:
        raise ValueError("Case manifest digest mismatch")
    vendor_files = {**sources["bfcl_members_sha256"],
                    "evaluate-v2.0.py": sources["sources"]["evaluate-v2.0.py"]["sha256"]}
    for name, expected in vendor_files.items():
        if name.startswith("bfcl_eval/data/"):
            continue
        if digest((bundle / "vendor" / name).read_bytes()) != expected:
            raise ValueError(f"Scorer digest mismatch: {name}")
    return load_lines(case_data)


def trial(bundle, cases, inference):
    dev_wdc = [case for case in cases if case["suite"] == "wdc" and case["split"] == "development"]
    dev_squad = [case for case in cases if case["suite"] == "squad" and case["split"] == "development"]
    wdc_trials = [
        {"threshold": threshold, **matching_metrics([
            {"gold": case["gold"], "prediction": title_overlap(case, threshold)} for case in dev_wdc
        ])}
        for threshold in (0.25, 0.4, 0.55, 0.7)
    ]
    squad_trials = []
    for threshold in (0, -2, 2):
        matches = []
        for case in dev_squad:
            row = inference.get(case["id"], {})
            if row.get("status") == "output":
                raw = row["raw"]
                prediction = raw["span"] if raw["margin"] > threshold else ""
                matches.append(score(bundle, case, prediction)["token_f1"])
        squad_trials.append({"threshold": threshold, "scored": len(matches),
                             "expected": len(dev_squad), "token_f1": sum(matches) / len(dev_squad)})
    return {
        "wdc_threshold": max(wdc_trials, key=lambda row: row["f1"] or 0)["threshold"],
        "squad_threshold": max(squad_trials, key=lambda row: row["token_f1"])["threshold"],
        "wdc_development_trials": wdc_trials, "squad_development_trials": squad_trials,
    }


def predict(case, variant, config, inference):
    result = {"id": case["id"], "status": "output", "origin": "deterministic_baseline"}
    if variant == "title-equality":
        left, right = [" ".join(re.findall(r"[^\W_]+", (v or "").casefold())) for v in case["input"]]
        value = int(bool(left) and left == right)
    elif variant == "title-overlap":
        result["origin"] = "deterministic_candidate"
        value = title_overlap(case, config["wdc_threshold"])
    elif variant == "always-abstain":
        value = ""
    elif variant == "tinyroberta":
        saved = inference.get(case["id"])
        if saved is None:
            return None
        result.update(saved, origin="stored_local_cpu_inference")
        if result["status"] != "output":
            return result
        raw = saved["raw"]
        value = raw["span"] if raw["margin"] > config["squad_threshold"] else ""
    else:
        if variant == "keyword-tool":
            result["origin"] = "deterministic_candidate"
        value = tool_prediction(case["input"], variant == "keyword-tool")
    result["prediction"] = value
    return result


def publish(path, payload):
    tmp = path.with_suffix(".tmp")
    with tmp.open("xb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    tmp.rename(path)


def run(bundle, attempt, omit_abstention):
    cases = get_cases(bundle)
    inference_data = (bundle / "inference.json").read_bytes()
    inference = by_id(json.loads(inference_data)["outputs"])
    config = trial(bundle, cases, inference)
    holdout = [case for case in cases if case["split"] == "holdout"]
    omitted = (next(case["id"] for case in holdout if case["suite"] == "squad" and not case["gold"])
               if omit_abstention else None)
    attempt.mkdir(parents=True)
    hashes = {}
    for suite, variants in VARIANTS.items():
        for variant in variants:
            rows = [
                predict(case, variant, config, inference)
                for case in holdout if case["suite"] == suite
                and not (variant == "always-abstain" and case["id"] == omitted)
            ]
            filename = f"{variant}.jsonl"
            payload = b"".join(json_bytes(row) for row in rows if row is not None)
            publish(attempt / filename, payload)
            hashes[filename] = digest(payload)
    publish(attempt / "manifest.json", json_bytes({
        "schema": 1, "attempt": attempt.name, "files": hashes,
        "sources_sha256": digest((bundle / "sources.json").read_bytes()),
        "inference_sha256": digest(inference_data), "config": config, "omitted": omitted,
    }))


def evaluate_variant(bundle, cases, predictions):
    outputs = by_id(predictions)
    expected_ids = {case["id"] for case in cases}
    if outputs.keys() - expected_ids:
        raise ValueError(f"Unexpected IDs: {sorted(outputs.keys() - expected_ids)}")
    rows = []
    for case in cases:
        output = outputs.get(case["id"], {"status": "missing"})
        status = output["status"]
        row = {"id": case["id"], "gold": case["gold"], **output}
        if status == "output":
            try:
                row["score"] = score(bundle, case, output["prediction"])
                status = "scored"
            except (TypeError, ValueError, KeyError, IndexError) as exc:
                status = "error"
                row["detail"] = f"{type(exc).__name__}: {exc}"
        elif status not in {"missing", "timeout", "error"}:
            raise ValueError(f"Invalid case status: {status}")
        rows.append(dict(row, status=status))
    return rows


def summarize(suite, rows):
    counts = Counter(row["status"] for row in rows)
    scored = [row for row in rows if row["status"] == "scored"]
    errors = [row["id"] for row in scored if not row["score"]["correct"]]
    report = {
        "expected": len(rows), **{key: counts[key] for key in STATUSES},
        "coverage": len(scored) / len(rows), "correct": len(scored) - len(errors),
        "wrong": len(errors), "first_wrong_id": errors[0] if errors else None,
        "missing_ids": [row["id"] for row in rows if row["status"] == "missing"],
        "error_ids": [row["id"] for row in rows if row["status"] == "error"],
        "timeout_ids": [row["id"] for row in rows if row["status"] == "timeout"],
    }
    if suite == "wdc":
        report.update(matching_metrics(scored))
    elif suite == "squad":
        unanswerable = sum(not row["gold"] for row in rows)
        abstentions = sum(row["score"]["abstained"] and not row["gold"] for row in scored)
        report.update(exact_match=(len(scored) - len(errors)) / len(rows),
                      token_f1=sum(row["score"]["token_f1"] for row in scored) / len(rows),
                      correct_abstentions=abstentions, expected_unanswerable=unanswerable,
                      abstention_recall=ratio(abstentions, unanswerable))
    else:
        report["accuracy"] = (len(scored) - len(errors)) / len(rows)
    return report


def verify(bundle, attempt, details=None):
    manifest = (attempt / "manifest.json").read_bytes()
    metadata = json.loads(manifest)
    if metadata["schema"] != 1 or metadata["attempt"] != attempt.name:
        raise ValueError("Attempt identity mismatch")
    for filename in ("sources", "inference"):
        if digest((bundle / f"{filename}.json").read_bytes()) != metadata[f"{filename}_sha256"]:
            raise ValueError(f"{filename} digest mismatch")
    cases = get_cases(bundle)
    reports = {}
    for suite, variants in VARIANTS.items():
        expected = [case for case in cases if case["suite"] == suite and case["split"] == "holdout"]
        for variant in variants:
            filename = f"{variant}.jsonl"
            payload = (attempt / filename).read_bytes()
            if digest(payload) != metadata["files"][filename]:
                raise ValueError(f"Output digest mismatch: {filename}")
            rows = evaluate_variant(bundle, expected, load_lines(payload))
            reports[variant] = summarize(suite, rows)
            if details:
                (details / filename).write_bytes(b"".join(map(json_bytes, rows)))
    return {"attempt": attempt.name, "manifest_sha256": digest(manifest),
            "suites": reports, "development": metadata["config"]}


def replay(bundle, attempt, variant, case_id):
    verify(bundle, attempt)
    suite = next(suite for suite, variants in VARIANTS.items() if variant in variants)
    case = next(case for case in get_cases(bundle) if case["suite"] == suite and case["id"] == case_id
                and case["split"] == "holdout")
    predictions = load_lines((attempt / f"{variant}.jsonl").read_bytes())
    row, = evaluate_variant(bundle, [case], [p for p in predictions if p["id"] == case_id])
    return {"case": case, "outcome": row}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("run", "verify", "replay"))
    parser.add_argument("bundle", type=Path)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("--omit-abstention", action="store_true")
    parser.add_argument("--details", type=Path)
    parser.add_argument("--variant", choices=tuple(v for variants in VARIANTS.values() for v in variants))
    parser.add_argument("--case-id")
    args = parser.parse_args()
    if args.action == "run":
        run(args.bundle, args.attempt, args.omit_abstention)
    elif args.action == "verify":
        print(json_bytes(verify(args.bundle, args.attempt, args.details)).decode(), end="")
    else:
        print(json.dumps(replay(args.bundle, args.attempt, args.variant, args.case_id),
                         ensure_ascii=False, indent=2))
