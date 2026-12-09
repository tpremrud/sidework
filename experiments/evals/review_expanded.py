"""Review the expanded split, score all decisions again, and audit the live replay."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import runpy
from zipfile import ZipFile

from archil_expanded import confirm_stdout
from expanded import compare_reports, verify
from prepare import BFCL_GOLD, digest, json_bytes, load_lines
from prepare_expanded import cluster_ids, wdc_rows


def one_group(bundle, suite):
    return [row for row in load_lines((bundle / "cases.jsonl").read_bytes()) if row["suite"] == suite]


def split_review(cache, inputs, smoke):
    final_bundle, dev_bundle = inputs / "holdout", inputs / "development"
    check = {}
    for suite in ("wdc", "squad", "bfcl"):
        final, development, previously_seen = (
            one_group(bundle, suite) for bundle in (final_bundle, dev_bundle, smoke)
        )
        assert len({row["id"] for row in final}) == len(final)
        assert {row["id"] for row in final}.isdisjoint(row["id"] for row in development + previously_seen)
        check[suite] = {"development": len(development), "fresh": len(final)}
        if suite == "wdc":
            with ZipFile(cache / "wdc.zip") as archive:
                all_development = wdc_rows(archive, "000un_train_large") + wdc_rows(archive, "000un_valid_large")
                published = {row["id"]: row["gold"] for row in wdc_rows(archive, "100un_gs")}
            covered = cluster_ids(final)
            smoke_final = [row for row in previously_seen if row["split"] == "holdout"]
            assert covered.isdisjoint(cluster_ids(all_development + smoke_final))
            assert all(published[row["id"]] == row["gold"] for row in final)
            check[suite]["final_entities"] = len(covered)
        elif suite == "squad":
            assert {row["article"] for row in final}.isdisjoint(
                row["article"] for row in development + previously_seen)
        else:
            with ZipFile(cache / "bfcl.whl") as archive:
                published = {row["id"]: row["ground_truth"] for row in load_lines(archive.read(BFCL_GOLD))}
            assert all(row["gold"] == published[row["id"]] for row in final)
    return check


def verify_official_squad(cache, final_bundle, evidence, complete):
    official = runpy.run_path(str(cache / "evaluate-v2.0.py"))
    case_rows = one_group(final_bundle, "squad")
    qa_by_article = {}
    for row in case_rows:
        qa_by_article.setdefault(row["article"], []).append(
            {"id": row["id"], "answers": [{"text": answer} for answer in row["gold"]]})
    as_official = [{"paragraphs": [{"qas": qas}]} for qas in qa_by_article.values()]
    for variant in ("baseline", "prior", "winner"):
        path = evidence / "complete" / f"squad-{variant}.jsonl.gz"
        rows = load_lines(gzip.decompress(path.read_bytes()))
        predictions = {row["id"]: row["prediction"] for row in rows if row["status"] == "output"}
        exact, f1 = official["get_raw_scores"](as_official, predictions)
        values = official["make_eval_dict"](exact, f1)
        expected = complete["variants"][f"squad-{variant}"]
        assert values["total"] == len(case_rows)
        assert abs(values["f1"] / 100 - expected["token_f1"]) < 1e-13
        assert abs(values["exact"] / 100 - expected["exact_match"]) < 1e-13


def paired_changes(evidence, suite):
    columns = {}
    for variant in ("prior", "winner"):
        file = evidence / "scored" / f"{suite}-{variant}.jsonl.gz"
        columns[variant] = {r["id"]: r for r in load_lines(gzip.decompress(file.read_bytes()))}
    changes = Counter()
    examples = {}
    for cid, prior in columns["prior"].items():
        winner = columns["winner"][cid]
        if prior.get("prediction") == winner.get("prediction"):
            continue
        old_correct = prior.get("score", {}).get("correct")
        new_correct = winner.get("score", {}).get("correct")
        kind = "corrected" if new_correct and not old_correct else "regressed" if old_correct and not new_correct else "same_correctness"
        changes[kind] += 1
        examples.setdefault(kind, cid)
    return {"counts": dict(changes), "example_ids": examples}


def review(cache, inputs, smoke, evidence):
    splits = split_review(cache, inputs, smoke)
    bundle = inputs / "holdout"
    freeze = evidence / "selection.json"
    clean, omission = (verify(bundle, freeze, evidence / name) for name in ("complete", "omission"))
    verify_official_squad(cache, bundle, evidence, clean)
    for label, local in (("complete", clean), ("omission", omission)):
        compare_reports(local, json.loads((evidence / f"{label}-report.json").read_bytes()))
    active = clean["variants"]
    assert all(row["scored"] == row["expected"] and not (row["error"] or row["missing"] or row["timeout"])
               for row in active.values())
    before, after = active["squad-baseline"], omission["variants"]["squad-baseline"]
    missing, = after["missing_ids"]
    assert before["expected"] == after["expected"] and after["scored"] == before["scored"] - 1
    assert after["correct_abstentions"] == before["correct_abstentions"] - 1
    assert after["expected_unanswerable"] == before["expected_unanswerable"]
    assert next(row for row in one_group(bundle, "squad") if row["id"] == missing)["gold"] == []
    assert all(summary == omission["variants"][key] for key, summary in active.items() if key != "squad-baseline")
    assert after["missing"] == 1 and after["timeout"] == after["error"] == 0
    raw = (evidence / "inference.json").read_bytes()
    cloud = load_lines((evidence / "archil.jsonl").read_bytes())
    dispatch = next(row for row in cloud if row["event"] == "dispatch")
    stage = next(row for row in cloud if row["event"] == "staged")
    exit_row = next(row for row in cloud if row["event"] == "exit")
    assert dispatch["role"] == "fresh-reader" and dispatch["read_only"] and exit_row["status"] == 0
    assert stage["utc"] < dispatch["utc"]
    confirmed = confirm_stdout(exit_row["stdout"], evidence)
    assert confirmed["verified_inference_sha256"] == digest(raw)
    return {
        "functional": {"splits": splits, "official_squad_crosscheck": "pass", "full_variant_coverage": "pass"},
        "adversarial": {"missing_id": missing, "expected": after["expected"], "scored": after["scored"],
                        "correct_abstentions": after["correct_abstentions"],
                        "unanswerable": after["expected_unanswerable"], "other_variants_unchanged": True},
        "fresh": {"archil_run": cloud[0]["run_id"], "read_only": True, **confirmed},
        "paired_changes": {suite: paired_changes(evidence, suite) for suite in splits},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("cache", "inputs", "smoke", "evidence"):
        parser.add_argument(arg, type=Path)
    a = parser.parse_args()
    print(json_bytes(review(a.cache, a.inputs, a.smoke, a.evidence)).decode(), end="")
