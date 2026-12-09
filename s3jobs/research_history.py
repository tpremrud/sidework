"""Read published local evidence without accepting a damaged neighboring record."""

import json
from datetime import datetime
from pathlib import Path
import re
from uuid import UUID

from research_worker import check_snapshot, sha


def receipt_for(path):
    return path.with_name(path.name + ".sha256")


def verify_outcome(path, raw, record, default_check):
    # An outcome embeds its source snapshot, so an older result remains readable
    # even when its separately stored replay inputs are unavailable.
    version = record.get("localReceiptVersion")
    record = {k: v for k, v in record.items() if k != "localReceiptVersion"}
    extra = {"runId", "completedAt", "rule", "eligible"}
    snapshot = {key: value for key, value in record.items() if key not in extra}
    snapshot["sourceCalls"] = len(snapshot["sources"])
    check_snapshot(snapshot, record["snapshotId"])
    if record["sourceCalls"] != 0 or not re.fullmatch(r"[0-9a-f]{32}", record["runId"]):
        raise ValueError("invalid result receipt")
    datetime.fromisoformat(record["completedAt"])
    try:
        expected = json.loads(receipt_for(path).read_bytes())
    except FileNotFoundError:
        # Before this reader, SideWork did not persist local result digests.
        # A known comparison can still be checked from its saved public inputs.
        if version is not None:
            raise ValueError("accepted result receipt is missing")
        if record["scriptSha256"] != default_check:
            raise ValueError("older custom check has no verification receipt")
        rules = record["rule"]
        if not rules or not all(isinstance(v, str) and re.fullmatch(r"[0-9]+\.[0-9]+", v) for v in rules):
            raise ValueError("invalid saved rule")
        eligible = [s["django"] for s in snapshot["sources"] if s["verified"] and
                    set(rules).issubset(s["documented_python_minors"])]
        if record["eligible"] != eligible:
            raise ValueError("older result disagrees with its saved evidence")
        return "recomputed"
    if expected != sha(raw):
        raise ValueError("saved result differs from its accepted digest")
    return "receipt"


def history(root, default_script):
    snapshots, results, issues = [], [], []
    check = sha(default_script.read_bytes())
    for kind in ("snapshots", "results"):
        directory = root / kind
        if not directory.exists():
            continue
        # Accepted receipts also identify a result that has gone missing since publication.
        paths = {p.with_suffix("") if kind == "results" and p.name.endswith(".json.sha256") else p
                 for p in directory.iterdir()}
        for path in sorted(paths):
            name = path.name
            identity = name.removesuffix(".json") if kind == "results" and name.endswith(".json") else name
            try:
                if str(UUID(identity)) != identity:
                    continue
            except ValueError:
                continue
            try:
                if kind == "snapshots":
                    record = json.loads((path / "snapshot.json").read_bytes())["record"]
                    check_snapshot(record, record["snapshotId"])
                    datetime.fromisoformat(record["observedAt"])
                    snapshots.append({**record, "path": str(path)})
                else:
                    raw = path.read_bytes()
                    record = json.loads(raw)
                    verification = verify_outcome(path, raw, record, check)
                    results.append({**record, "verification": verification})
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                issues.append({"kind": kind, "name": name, "error": str(exc)[:140]})
    snapshots.sort(key=lambda r: r["observedAt"], reverse=True)
    results.sort(key=lambda r: r["completedAt"], reverse=True)
    return {"snapshots": snapshots, "results": results, "issues": issues}
