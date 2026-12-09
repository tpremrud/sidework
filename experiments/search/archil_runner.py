"""Run one matched ESCI checkpoint against an existing Archil disk.

The default prints a local plan. --live stages the frozen files, runs W default-size
workers plus a fresh verifier, and exports its small summary for digest comparison.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shlex
import sys
import time
from uuid import uuid4


HERE = Path(__file__).resolve().parent
SDK_VERSION = "0.26.1"
PRICING = "https://docs.archil.com/administration/billing#usage-rates"
EXEC_USD = 0.05 / 1000
SUMMARY_LIMIT = 1024 * 1024
DATA_MOUNT = "/mnt/archil/source"
OUTPUT_MOUNT = "/mnt/archil/attempt"


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, value):
    temporary = path.with_suffix(".partial")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temporary.replace(path)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def storage_month_usd(byte_count):
    return byte_count * (0.20 / 2**30 + 0.025 / 10**9)


def peak_concurrency(calls):
    intervals = []
    for row in calls:
        if row["role"] == "run" and "worker" in row:
            worker = row["worker"]
            intervals.extend([(worker["start_ns"], 1), (worker["end_ns"], -1)])
    active = peak = 0
    for _, delta in sorted(intervals):
        active += delta
        peak = max(peak, active)
    return peak


def run_in_vm(spec):
    """Invoked only inside the mounted VM. The benchmark CLI is the same on both hosts."""
    import subprocess

    source = Path(spec["source"])
    output = Path(spec["output"])
    role = spec["role"]
    files = spec["hashes"]
    check = files if role == "verify" else {"benchmark.py": files["benchmark.py"]}
    for name, expected in check.items():
        if file_digest(source / name) != expected:
            raise ValueError(f"Snapshot file digest mismatch: {name}")
    args = [sys.executable, "-B", str(source / "benchmark.py"), role,
            str(source), str(output), *spec["arguments"]]
    receipt = {"python": platform.python_version(), "machine": platform.machine(),
               "start_ns": time.time_ns()}
    start = time.monotonic()
    # The CLI can print the full summary. Only the bounded receipt travels over stdout.
    result = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    receipt.update(end_ns=time.time_ns(), seconds=time.monotonic() - start, exit_code=result.returncode)
    if result.returncode:
        receipt["stderr_tail"] = result.stderr[-3000:]
    elif role == "verify":
        rows = output / "queries.jsonl"
        summary = output / "summary.json"
        receipt.update(rows_sha256=file_digest(rows), rows_bytes=rows.stat().st_size,
                       summary_sha256=file_digest(summary), summary_bytes=summary.stat().st_size,
                       output_bytes=sum(p.stat().st_size for p in output.rglob("*") if p.is_file()))
    print(json.dumps(receipt), flush=True)
    return int(result.returncode != 0)


def source_snapshot(input_dir):
    paths = {name: input_dir / name for name in ("manifest.json", "stats.json.gz", "test.jsonl.gz")}
    paths.update({"benchmark.py": HERE / "benchmark.py", "archil_runner.py": Path(__file__).resolve()})
    info = {name: {"sha256": file_digest(path), "bytes": path.stat().st_size}
            for name, path in sorted(paths.items())}
    snapshot_id = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()
    return paths, info, "sidework-search/snapshots/" + snapshot_id


def stage(disk, paths, info, snapshot, report):
    for name, path in paths.items():
        entry = info[name]
        key = f"{snapshot}/{name}"
        previous = disk.head_object(key)
        if previous is None:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError(f"File changed during staging: {name}")
            disk.put_object(key, data)
            report["uploaded_bytes"] += len(data)
            report["uploaded_files"].append(name)
        elif previous.size != entry["bytes"]:
            raise ValueError(f"Wrong size in an existing immutable snapshot: {name}")
        else:
            report["reused_files"].append(name)


def worker_call(client, mounts, action, args, snapshot_info, phase, worker_index=None):
    options = ["--batches", str(args.batches), "--split", "test",
               "--variants", args.variants, "--run-id", args.run_id]
    if action == "run":
        options += ["--workers", str(args.workers), "--worker-index", str(worker_index)]
    spec = {"source": DATA_MOUNT, "output": OUTPUT_MOUNT, "role": action, "arguments": options,
            "hashes": {name: item["sha256"] for name, item in snapshot_info.items()}}
    command = shlex.join(["python3", "-B", f"{DATA_MOUNT}/archil_runner.py", "_vm", json.dumps(spec)])
    row = {"role": action, "worker_index": worker_index, "submitted_utc": utc_now(),
           "status": "dispatched_outcome_unknown", "default_size_exec_list_usd": EXEC_USD}
    name = "verify" if worker_index is None else f"worker-{worker_index:04}"
    receipt_path = phase / f"{name}.json"
    write_json(receipt_path, row)
    start = time.monotonic()
    try:
        process = client.exec(command=command, disks=mounts, stream=True, timeout_seconds=295)
        row["started_response_utc"] = utc_now()
        result = process.wait()
        row.update(status=result.status, exit_code=result.exit_code, exit_reason=result.exit_reason)
        if result.stdout.strip():
            row["worker"] = json.loads(result.stdout)
        if result.stderr:
            row["stderr_tail"] = result.stderr[-3000:]
        if result.exit_code != 0 or result.status != "completed" or row.get("worker", {}).get("exit_code") != 0:
            raise RuntimeError(f"{action} failed, inspect its call receipt")
        return row
    except Exception as exc:
        # SDK connection errors can include signed URLs. Record only type/status/code.
        row["error_type"] = type(exc).__name__
        row["error_http_status"] = getattr(exc, "status", None)
        row["error_code"] = getattr(exc, "code", None)
        raise RuntimeError(f"{action} {worker_index}: {type(exc).__name__}") from None
    finally:
        row.update(returned_utc=utc_now(), elapsed_seconds=time.monotonic() - start)
        write_json(receipt_path, row)


def open_disk(client, args):
    if args.disk_id:
        return client.disks.get(args.disk_id)
    disks = [d for d in client.disks.list(name=args.disk_name) if d.name == args.disk_name]
    if len(disks) != 1:
        raise ValueError(f"Expected exactly one existing disk named {args.disk_name}, found {len(disks)}")
    return disks[0]


def compare_summary(disk, attempt, local_sha, remote, destination):
    key = f"{attempt}/summary.json"
    expected_size = remote["summary_bytes"]
    metadata = disk.head_object(key)
    if metadata is None or expected_size > SUMMARY_LIMIT or metadata.size != expected_size:
        raise ValueError("Remote summary is missing, exceeds 1 MiB or has an unexpected size")
    data = disk.get_object(key)
    if len(data) != expected_size or hashlib.sha256(data).hexdigest() != remote["summary_sha256"]:
        raise ValueError("Exported summary bytes differ from the fresh verifier's digest")
    destination.write_bytes(data)
    if not local_sha == remote["rows_sha256"] == json.loads(data)["rows_sha256"]:
        raise ValueError("Local and Archil canonical per-query row digests differ")
    return len(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("local_output", type=Path, help="Verified Mac run with the identical run ID and variants")
    parser.add_argument("receipt_dir", type=Path, help="New local directory for call receipts and cloud summary")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--batches", required=True, type=int)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--variants", default="baseline,attributes")
    parser.add_argument("--region", default=os.getenv("ARCHIL_REGION", "aws-us-east-1"))
    parser.add_argument("--disk-id", default=os.getenv("SIDEWORK_ARCHIL_DISK_ID"))
    parser.add_argument("--disk-name", default="sidework-d0")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.workers <= args.batches:
        parser.error("workers must be between one and the number of logical batches")
    paths, info, snapshot = source_snapshot(args.input_dir)
    local_sha = file_digest(args.local_output / "queries.jsonl")
    local_summary = json.loads((args.local_output / "summary.json").read_bytes())
    expected = {"rows_sha256": local_sha, "run_id": args.run_id, "split": "test",
                "runner_sha256": info["benchmark.py"]["sha256"],
                "input_manifest_sha256": info["manifest.json"]["sha256"],
                "input_sha256": {name: info[name]["sha256"] for name in ("test.jsonl.gz", "stats.json.gz")},
                "batches_verified": args.batches, "workers": args.workers}
    for key, value in expected.items():
        if local_summary[key] != value:
            raise ValueError(f"Local comparison does not match requested checkpoint: {key}")
    if set(local_summary["mean_ndcg_at_10"]) != set(args.variants.split(",")):
        raise ValueError("Local comparison covers different rankers")
    output_bytes = sum(p.stat().st_size for p in args.local_output.rglob("*") if p.is_file())
    source_bytes = sum(item["bytes"] for item in info.values())
    planned_calls = args.workers + 1
    report = {"run_id": args.run_id, "batches": args.batches, "worker_lanes": args.workers,
              "variants": args.variants, "split": "test", "sdk": SDK_VERSION, "region": args.region,
              "local_rows_sha256": local_sha, "snapshot": snapshot, "source_files": info,
              "pinned_input_and_code_bytes": source_bytes, "planned_default_size_execs": planned_calls,
              "local_reference_output_bytes": output_bytes, "pricing_source": PRICING,
              "planned_exec_list_usd": planned_calls * EXEC_USD,
              "estimated_one_month_storage_usd": storage_month_usd(source_bytes + output_bytes),
              "summary_export_limit_bytes": SUMMARY_LIMIT, "list_rate_egress_usd_per_gb": 0.07,
              "mode": "live" if args.live else "plan"}
    if not args.live:
        print(json.dumps(report, indent=2))
        return

    if version("archil") != SDK_VERSION:
        parser.error("Use archil==" + SDK_VERSION)
    from archil import Archil, ExecMountSpec
    token = os.getenv("ARCHIL_API_KEY") or (Path.home() / ".config/sidework/archil-api-key").read_text().strip()
    args.receipt_dir.mkdir(parents=True, exist_ok=False)
    call_dir = args.receipt_dir / "calls"
    call_dir.mkdir()
    attempt = "sidework-search/attempts/" + uuid4().hex
    report.update(started_utc=utc_now(), attempt=attempt, accepted=False, uploaded_bytes=0,
                  uploaded_files=[], reused_files=[])
    report_path = args.receipt_dir / "receipt.json"
    write_json(report_path, report)
    overall_start = time.monotonic()
    try:
        with Archil(api_key=token, region=args.region, max_throttle_wait=0) as client:
            disk = open_disk(client, args)
            report["disk_id"] = disk.id
            start = time.monotonic()
            stage(disk, paths, info, snapshot, report)
            marker = json.dumps({"run_id": args.run_id, "snapshot": snapshot}).encode()
            disk.put_object(attempt + "/attempt.json", marker)
            report["stage_seconds"] = time.monotonic() - start
            report["attempt_marker_bytes"] = len(marker)
            mounts = {"source": ExecMountSpec(disk.id, subdirectory=snapshot, read_only=True),
                      "attempt": ExecMountSpec(disk.id, subdirectory=attempt, conditional=True)}
            write_json(report_path, report)
            compute_start = time.monotonic()
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                futures = [pool.submit(worker_call, client, mounts, "run", args, info, call_dir, i)
                           for i in range(args.workers)]
                for future in futures:
                    future.result()
            row = worker_call(client, mounts, "verify", args, info, call_dir)
            report["compute_and_verify_seconds"] = time.monotonic() - compute_start
            remote = row["worker"]
            report["summary_export_bytes"] = compare_summary(
                disk, attempt, local_sha, remote, args.receipt_dir / "summary.json")
            report.update(accepted=True, remote_rows_sha256=remote["rows_sha256"],
                          remote_rows_bytes=remote["rows_bytes"], remote_output_bytes=remote["output_bytes"])
    except Exception as exc:
        report.update(failure_type=type(exc).__name__, failure_http_status=getattr(exc, "status", None))
        if isinstance(exc, (ValueError, RuntimeError)) and type(exc).__module__ == "builtins":
            report["failure"] = str(exc)
        raise SystemExit(f"Archil checkpoint incomplete. Inspect {report_path}") from None
    finally:
        calls = [json.loads(p.read_text()) for p in sorted(call_dir.glob("*.json"))]
        report.update(elapsed_seconds=time.monotonic() - overall_start, ended_utc=utc_now(),
                      execs_attempted=len(calls), execs_completed=sum(c.get("status") == "completed" for c in calls),
                      attempted_exec_list_usd=len(calls) * EXEC_USD,
                      observed_peak_worker_commands=peak_concurrency(calls),
                      observed_interval_source="Worker UTC clocks around benchmark subprocesses",
                      metered_cost_usd=None)
        write_json(report_path, report)
    print(json.dumps({"accepted": report["accepted"], "receipt": str(report_path),
                      "rows_sha256": report["remote_rows_sha256"]}))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "_vm":
        sys.exit(run_in_vm(json.loads(sys.argv[2])))
    main()
