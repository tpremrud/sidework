"""Bound list-price usage from producer and verifier receipts and post-removal inventory."""

import argparse
from datetime import datetime
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_bytes())


def main(root):
    receipt_paths = [root / "runtime-smoke.json", root / "verifier/receipt.json"]
    for name in ("smoke", "pilot", "diagnostic"):
        receipt_paths.extend((root / name / "receipts").glob("*.json"))
    receipts = [load(path) for path in receipt_paths]
    if any(r.get("exit") != 0 for r in receipts):
        raise ValueError("An unsuccessful invocation needs explicit accounting")
    units = sum(max((r["vcpu"] + 1) // 2, (r["mib"] + 4095) // 4096) for r in receipts)
    clean = load(root / "retention.json")
    before = load(root / "before.json")
    hours = (
        datetime.fromisoformat(clean["utc"]) - datetime.fromisoformat(before["utc"])
    ).total_seconds() / 3600
    retained = clean["retained_bytes"]
    transient = clean["removed_bytes"]
    retention_usd = retained / 2**30 * 0.20 + retained / 1e9 * 0.025
    transient_upper = (
        (transient / 2**30 * 0.20 + transient / 1e9 * 0.025) * hours / (28 * 24)
    )
    # Count delivered answer files and stdout/stderr. Allocate ample transfer for control-plane responses.
    payload_bytes = sum(
        f.stat().st_size
        for group in ("smoke", "pilot", "diagnostic")
        for f in (root / group / "answers").glob("*.json")
    )
    stdio_bytes = sum(
        len(r.get(k, "").encode()) for r in receipts for k in ("stdout", "stderr")
    )
    transfer_allowance = max(10_000_000, 2 * (payload_bytes + stdio_bytes))
    return {
        "successful_execs": len(receipts),
        "default_size_units": units,
        "list_compute_usd": units * 0.00005,
        "first_month_retained_bytes": retained,
        "first_month_retained_usd": retention_usd,
        "temporary_model_runtime_bytes": transient,
        "temporary_hours_upper": hours,
        "temporary_storage_usd_upper": transient_upper,
        "exported_answer_bytes": payload_bytes,
        "returned_stdio_bytes": stdio_bytes,
        "outgoing_transfer_allowance_bytes": transfer_allowance,
        "list_estimate_including_transfer_allowance_usd": units * 0.00005
        + retention_usd
        + transient_upper
        + transfer_allowance / 1e9 * 0.07,
        "meter_before": before,
        "meter_after": clean["post_cleanup_meter"],
        "method": "Account totals are shared and may lag. Storage assumes one month active and archived for all surviving prefix objects, original runtime fully active from first budget check through cleanup, and a short 28-day billing month. Transfer has an estimated allowance and is not provider-attributed. Codex subscription share unallocated; model inference ran inside Archil CPU exec. No forecast holdout calls.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    a.output.write_text(json.dumps(main(a.evidence), indent=2) + "\n")
