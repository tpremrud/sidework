"""Invoke the real multilingual command line against corrupted attempt copies."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path("experiments/search/multilingual")
RUN_ID = "mlesci-261208-test-v1"
OPTIONS = ["--batches", "100", "--workers", "4", "--split", "test", "--run-id", RUN_ID]
BATCH = "batch-0003.jsonl"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_first_row(output, change):
    file = output / BATCH
    lines = file.read_bytes().splitlines(keepends=True)
    row = json.loads(lines[0])
    change(row)
    lines[0] = json.dumps(row, ensure_ascii=False).encode() + b"\n"
    file.unlink()
    file.write_bytes(b"".join(lines))


def swap_locale(row):
    row["locale"] = "us" if row["locale"] != "us" else "es"


def duplicate_product(row):
    ranking = row["rankings"]["selected"]["top"]
    assert len(ranking) >= 2
    ranking[1] = {**ranking[0], "rank": ranking[1]["rank"]}


def falsify_timing_locale(output):
    file = output / "worker-0.json"
    worker = json.loads(file.read_bytes())
    timing_ids = worker["query_ns"]
    original_key = next(iter(timing_ids))
    locale, query_id = original_key.split("/", 1)
    other_locale = "us" if locale != "us" else "es"
    replacement = f"{other_locale}/{query_id}"
    assert replacement not in timing_ids
    timing_ids[replacement] = timing_ids.pop(original_key)
    file.unlink()
    file.write_text(json.dumps(worker))


def verify_command(python, input_dir, output):
    return [python, "-B", str(ROOT / "rank_benchmark.py"), "verify",
            str(input_dir), str(output), *OPTIONS]


def result(name, command, folder, expected):
    completed = subprocess.run(command, capture_output=True, text=True, timeout=35)
    stderr = completed.stderr.splitlines()[-1] if completed.stderr else ""
    emitted = [name for name in ("summary.json", "queries.jsonl", "test-manifest.json", "test.jsonl.gz")
               if (folder / name).exists()]
    record = {"name": name, "exit_code": completed.returncode, "error": stderr, "published": emitted}
    assert completed.returncode == 1 and expected in stderr and not emitted, record
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--attempt", type=Path, default=ROOT / "runs/local-100")
    parser.add_argument("--inputs", type=Path, default=ROOT / "data")
    parser.add_argument("--only-guard", action="store_true")
    args = parser.parse_args()
    checks = []
    evidence = {
        "runner_sha256": sha(ROOT / "rank_benchmark.py"),
        "prepare_sha256": sha(ROOT / "prepare_inputs.py"),
        "cases": checks,
    }
    with tempfile.TemporaryDirectory(prefix="mlesci-adversarial-") as folder:
        scratch = Path(folder)
        prepare = scratch / "fresh-output"
        bad_source = scratch / "nonexistent-raw-source"
        guard_cmd = [args.python, "-B", str(ROOT / "prepare_inputs.py"),
                     str(bad_source), str(prepare), "--split", "test"]
        checks.append(result("missing_frozen_recipe_with_nonexistent_source", guard_cmd, prepare,
                             "freeze the development recipe before opening held-out judgments"))
        assert not prepare.exists()
        if args.only_guard:
            print(json.dumps(evidence, indent=2))
            return

        local_summary = json.loads((args.attempt / "summary.json").read_bytes())
        assert local_summary["run_id"] == RUN_ID
        assert local_summary["batches_verified"] == 100
        evidence.update(accepted_reference=args.attempt.name,
                        accepted_rows_sha256=local_summary["rows_sha256"],
                        recipe_sha256=sha(args.inputs / "recipe.json"))
        artifacts = [*args.attempt.glob("batch-*.jsonl"), *args.attempt.glob("worker-*.json")]
        assert len(artifacts) == 104
        cases = (
            ("missing_batch_3", lambda out: (out / BATCH).unlink(), "missing batch 3"),
            ("same_count_wrong_query_locale", lambda out: replace_first_row(out, swap_locale),
             "query identity mismatch:"),
            ("same_count_duplicate_selected_product", lambda out: replace_first_row(out, duplicate_product),
             "ranking size or duplicate product:"),
            ("same_count_wrong_timing_locale", falsify_timing_locale,
             "invalid worker interval or locale-qualified timing IDs"),
        )
        for name, mutation, expected in cases:
            output = scratch / name
            output.mkdir()
            for artifact in artifacts:
                (output / artifact.name).symlink_to(artifact.resolve())
            mutation(output)
            checks.append(result(name, verify_command(args.python, args.inputs, output), output, expected))
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
