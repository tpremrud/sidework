import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path("experiments/search")
SOURCE = ROOT / "runs/local-10"
OPTIONS = ["--batches", "10", "--split", "test", "--variants", "baseline,attributes",
           "--run-id", "esci-us-heldout-20261208"]


def duplicate_rows(output):
    file = output / "batch-0003.jsonl"
    lines = file.read_bytes().splitlines(keepends=True)
    lines[0] = lines[1]
    file.write_bytes(b"".join(lines))


def wrong_timing_id(output):
    file = output / "worker-0.json"
    record = json.loads(file.read_text())
    old_id = next(iter(record["query_ns"]))
    record["query_ns"][f"wrong-{old_id}"] = record["query_ns"].pop(old_id)
    file.write_text(json.dumps(record))


def wrong_judgment(output):
    file = output / "batch-0003.jsonl"
    lines = file.read_bytes().splitlines(keepends=True)
    row = json.loads(lines[0])
    product = row["rankings"]["baseline"]["top"][0]
    product["label"] = "I" if product["label"] != "I" else "E"
    lines[0] = json.dumps(row).encode() + b"\n"
    file.write_bytes(b"".join(lines))


cases = {
    "missing_batch": (lambda output: (output / "batch-0003.jsonl").unlink(), "missing batch 3"),
    "same_count_duplicate_query": (duplicate_rows, "query identity mismatch:"),
    "same_count_wrong_timing_id": (wrong_timing_id, "invalid worker interval or query timing IDs"),
    "valid_count_wrong_label": (wrong_judgment, "product or rank mismatch:"),
}
with tempfile.TemporaryDirectory(prefix="esci-adversarial-") as tmp:
    for name, (mutation, expected) in cases.items():
        output = Path(tmp) / name
        output.mkdir()
        for pattern in ("batch-*.jsonl", "worker-*.json"):
            for artifact in SOURCE.glob(pattern):
                shutil.copyfile(artifact, output / artifact.name)
        mutation(output)
        cmd = [sys.executable, str(ROOT / "benchmark.py"), "verify", str(ROOT / "data"), str(output), *OPTIONS]
        result = subprocess.run(cmd, capture_output=True, text=True)
        stderr_last_line = result.stderr.splitlines()[-1] if result.stderr else ""
        published = [p.name for p in output.iterdir() if p.name in {"summary.json", "queries.jsonl"}]
        print(json.dumps({"case": name, "exit": result.returncode, "error": stderr_last_line, "published": published}))
        assert result.returncode and expected in stderr_last_line and not published, (name, result)
