"""Replay one frozen multilingual test checkpoint on the existing SideWork Disk.

Without --live this only checks the local results and prints the spending plan.
With --live it records a reservation before staging files or starting workers.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
import archil_runner as shared

PREFIX = "sidework-search-multilingual"
SDK_VERSION = "0.26.1"
SOURCE_LIMIT = 100_000_000
OUTPUT_LIMIT = 250_000_000
WORKERS = 4
BASE_SPEND = 0.0521
TOTAL_BUDGET = 6
INPUTS = ("test.jsonl.gz", "test-manifest.json", "stats.json.gz", "recipe.json")
SCRIPTS = ("rank_benchmark.py", "ranking.py", "benchmark.py", "archil_replay.py", "archil_runner.py")
# 5 default-size calls, 30 days' active + archive storage, plus conservative egress.
# Billing can lag. Count snapshot uploads, even though normal ingress is free.
RESERVE_USD = round((WORKERS + 1) * shared.EXEC_USD +
                    shared.storage_month_usd(SOURCE_LIMIT + OUTPUT_LIMIT) +
                    (4 * SOURCE_LIMIT + 4 * shared.SUMMARY_LIMIT + 10_000_000) * 0.07 / 10**9 + 0.001, 4)


def snapshot_files(input_dir):
    paths = {name: input_dir / name for name in INPUTS}
    paths.update({name: HERE / name for name in SCRIPTS})
    for name in ("benchmark.py", "archil_runner.py"):
        paths[name] = HERE.parent / name
    info = {name: {"bytes": path.stat().st_size, "sha256": shared.file_digest(path)}
            for name, path in sorted(paths.items())}
    if sum(p["bytes"] for p in info.values()) > SOURCE_LIMIT:
        raise ValueError("Frozen inputs and code exceed the 100 MB snapshot ceiling")
    digest = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()
    return paths, info, f"{PREFIX}/snapshots/{digest}"


def allocation(local_output, batches):
    """Per-call file lists partition the local run. Each call can publish at most its byte limit."""
    groups = []
    all_names = set()
    for i in range(WORKERS):
        batch_ids = range(i * batches // WORKERS, (i + 1) * batches // WORKERS)
        names = [f"batch-{index:04}.jsonl" for index in batch_ids] + [f"worker-{i}.json"]
        groups.append(names)
        all_names.update(names)
    final_names = ["queries.jsonl", "summary.json"]
    if set(p.name for p in local_output.iterdir()) != all_names | set(final_names):
        raise ValueError("Local output must contain only the verified batch, timing, rows and summary files")
    groups.append(final_names)
    limits = []
    for names in groups:
        size = sum((local_output / name).stat().st_size for name in names)
        # Timing strings differ by machine. Reserve at least 64 KiB per lane.
        limits.append(size + max(65536, size // 20))
    if sum(limits) + 4096 > OUTPUT_LIMIT:
        raise ValueError(f"Local output plus 5% and receipt overhead exceeds {OUTPUT_LIMIT} bytes")
    return groups, limits


def reserve(path, attempt, remaining):
    """Preserve worst-case charges across retries and simultaneous controller launches."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as ledger:
        fcntl.flock(ledger, fcntl.LOCK_EX)
        ledger.seek(0)
        previous = BASE_SPEND + sum(json.loads(line)["reserved_usd"] for line in ledger if line.strip())
        if RESERVE_USD > min(TOTAL_BUDGET - previous, remaining):
            raise ValueError("Insufficient unreserved search budget for this checkpoint")
        entry = {"at_utc": shared.utc_now(), "attempt": attempt, "reserved_usd": RESERVE_USD,
                 "cumulative_upper_usd": round(previous + RESERVE_USD, 6)}
        ledger.write(json.dumps(entry) + "\n")
        ledger.flush()
        os.fsync(ledger.fileno())
        return entry


def run_in_vm(spec):
    """Publish accepted filenames after the subprocess exits and their aggregate fits its allowance."""
    root = Path(spec["source"])
    out = Path(spec["attempt"])
    action = spec["action"]
    hashes = spec["hashes"]
    for name in hashes if action == "verify" else SCRIPTS:
        if shared.file_digest(root / name) != hashes[name]:
            raise ValueError(f"Changed staged file: {name}")
    names = spec["names"]
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        if action == "verify":
            for name in spec["previous"]:
                previous = out / name
                if not previous.is_file():
                    raise ValueError(f"Fresh verifier cannot open expected output: {name}")
                (work / name).symlink_to(previous)
        receipt = {"python": platform.python_version(), "machine": platform.machine(), "start_ns": time.time_ns()}
        start = time.monotonic()
        command = [sys.executable, "-B", str(root / "rank_benchmark.py"), action, str(root),
                   str(work), *spec["options"]]
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        receipt.update(end_ns=time.time_ns(), seconds=time.monotonic() - start, exit_code=result.returncode)
        if result.returncode:
            receipt["stderr_tail"] = result.stderr[-3000:]
        else:
            files = sorted(p.name for p in work.iterdir() if p.is_file() and not p.is_symlink())
            if files != sorted(names):
                raise ValueError("Generated filenames differ from the verified local run")
            total = sum((work / name).stat().st_size for name in files)
            if total > spec["byte_limit"]:
                raise ValueError(f"Result uses {total} bytes, exceeding {spec['byte_limit']}")
            publish_start = time.monotonic()
            for name in files:
                temporary_output = out / (name + ".partial")
                shutil.copyfile(work / name, temporary_output)
                temporary_output.replace(out / name)
            receipt.update(published_bytes=total, publish_seconds=time.monotonic() - publish_start)
            if action == "verify":
                for key, name in (("rows", "queries.jsonl"), ("summary", "summary.json")):
                    receipt[key + "_sha256"] = shared.file_digest(out / name)
                    receipt[key + "_bytes"] = (out / name).stat().st_size
    print(json.dumps(receipt), flush=True)
    return int(bool(result.returncode))


def dispatch(client, mounts, spec, path):
    row = {"role": spec["action"], "byte_limit": spec["byte_limit"], "status": "outcome_unknown",
           "submitted_utc": shared.utc_now(), "default_size_exec_list_usd": shared.EXEC_USD}
    shared.write_json(path, row)
    started = time.monotonic()
    try:
        command = shlex.join(["python3", "-B", shared.DATA_MOUNT + "/archil_replay.py", "_vm",
                              json.dumps(spec, separators=(",", ":"))])
        proc = client.exec(command=command, disks=mounts, stream=True, timeout_seconds=295)
        row["started_response_utc"] = shared.utc_now()
        result = proc.wait()
        row.update(status=result.status, exit_code=result.exit_code, exit_reason=result.exit_reason,
                   returned_output_bytes=len(result.stdout.encode()) + len(result.stderr.encode()))
        if result.stdout.strip():
            row["worker"] = json.loads(result.stdout)
        if result.stderr:
            row["stderr_tail"] = result.stderr[-3000:]
        if result.status != "completed" or result.exit_code != 0 or row.get("worker", {}).get("exit_code") != 0:
            raise RuntimeError("Worker failed")
        return row["worker"]
    except Exception as exc:
        row.update(error_type=type(exc).__name__, http_status=getattr(exc, "status", None),
                   error_code=getattr(exc, "code", None))
        raise RuntimeError(f"Check the call receipt in {path.name}") from None
    finally:
        row.update(returned_utc=shared.utc_now(), elapsed_seconds=time.monotonic() - started)
        shared.write_json(path, row)


def execute(args, paths, info, groups, limits, report):
    from archil import Archil, ExecMountSpec

    token = os.getenv("ARCHIL_API_KEY") or (Path.home() / ".config/sidework/archil-api-key").read_text().strip()
    snapshot = report["snapshot"]
    attempt = report["attempt"]
    report_path = args.receipt_dir / "receipt.json"
    call_dir = args.receipt_dir / "calls"
    call_dir.mkdir()
    with Archil(api_key=token, region=args.region, max_throttle_wait=0) as client:
        disk = shared.open_disk(client, args)
        report["disk_id"] = disk.id
        stage_start = time.monotonic()
        shared.stage(disk, paths, info, snapshot, report)
        marker = json.dumps({"run_id": args.run_id, "snapshot": snapshot}).encode()
        if len(marker) > 4096:
            raise ValueError("Attempt marker exceeds its 4 KiB allocation")
        disk.put_object(attempt + "/attempt.json", marker)
        report.update(stage_seconds=time.monotonic() - stage_start, attempt_marker_bytes=len(marker))
        shared.write_json(report_path, report)
        mounts = {"source": ExecMountSpec(disk.id, subdirectory=snapshot, read_only=True),
                  "attempt": ExecMountSpec(disk.id, subdirectory=attempt, conditional=True)}
        common = {"source": shared.DATA_MOUNT, "attempt": shared.OUTPUT_MOUNT,
                  "hashes": {name: file["sha256"] for name, file in info.items()}}
        flags = ["--split", "test", "--run-id", args.run_id, "--batches", str(args.batches),
                 "--workers", str(WORKERS)]
        start = time.monotonic()
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = []
            for i in range(WORKERS):
                spec = dict(common, action="run", options=[*flags, "--worker-index", str(i)],
                            names=groups[i], byte_limit=limits[i])
                futures.append(pool.submit(dispatch, client, mounts, spec, call_dir / f"worker-{i:04}.json"))
            for f in futures:
                f.result()
        spec = dict(common, action="verify", options=flags, names=groups[-1], byte_limit=limits[-1],
                    previous=[name for worker_files in groups[:-1] for name in worker_files])
        remote = dispatch(client, mounts, spec, call_dir / "verify.json")
        report["compute_and_verify_seconds"] = time.monotonic() - start
        report["summary_export_bytes"] = shared.compare_summary(
            disk, attempt, report["local_rows_sha256"], remote, args.receipt_dir / "summary.json")
        local = json.loads((args.local_output / "summary.json").read_bytes())
        cloud = json.loads((args.receipt_dir / "summary.json").read_bytes())
        compare_summaries(local, cloud)
        report.update(accepted=True, remote_rows_sha256=remote["rows_sha256"], remote_rows_bytes=remote["rows_bytes"])


def compare_summaries(local, cloud):
    timing_fields = {"peak_workers", "worker_wall_ns", "environments", "joint_rank_query_p50_ms", "joint_rank_query_p95_ms"}
    for key in (set(local) | set(cloud)) - timing_fields:
        if key not in local or key not in cloud or local[key] != cloud[key]:
            raise ValueError(f"Deterministic summary field differs: {key}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input_dir", type=Path)
    cli.add_argument("local_output", type=Path)
    cli.add_argument("receipt_dir", type=Path)
    cli.add_argument("--run-id", required=True)
    cli.add_argument("--batches", required=True, type=int)
    cli.add_argument("--workers", type=int, default=WORKERS, choices=[WORKERS])
    cli.add_argument("--region", default=os.getenv("ARCHIL_REGION", "aws-us-east-1"))
    cli.add_argument("--disk-id", default=os.getenv("SIDEWORK_ARCHIL_DISK_ID"))
    cli.add_argument("--remaining-usd", type=float, default=TOTAL_BUDGET - BASE_SPEND,
                     help="Available gross coordinator reservation for this dispatch")
    cli.add_argument("--live", action="store_true")
    args = cli.parse_args()
    if not WORKERS <= args.batches <= 1000:
        cli.error("The checkpoint must contain 4 through 1,000 logical batches")
    if not RESERVE_USD <= args.remaining_usd <= TOTAL_BUDGET:
        cli.error("Remaining dollars must cover the checkpoint and stay within the search reservation")
    paths, info, snapshot = snapshot_files(args.input_dir)
    recipe = json.loads(paths["recipe.json"].read_bytes())
    reference_path = HERE.parent / "evidence/scale-1000/receipt.json"
    original = json.loads(reference_path.read_bytes())
    if shared.file_digest(reference_path) != recipe["reference_us_receipt_sha256"] or not original["accepted"]:
        raise ValueError("Previous US receipt differs from the frozen reference")
    if args.live and not args.disk_id:
        cli.error("Live replay requires --disk-id or SIDEWORK_ARCHIL_DISK_ID")
    if info["benchmark.py"]["sha256"] != recipe["legacy_benchmark_sha256"]:
        raise ValueError("Previous US benchmark source differs from the frozen recipe")
    for name in ("ranking.py", "rank_benchmark.py"):
        if info[name]["sha256"] != recipe["freeze_code_sha256"][name]:
            raise ValueError(f"Ranker source differs from development freeze: {name}")
    local = json.loads((args.local_output / "summary.json").read_bytes())
    expected = {"run_id": args.run_id, "split": "test", "workers": WORKERS,
                "batches_verified": args.batches, "rows_sha256": shared.file_digest(args.local_output / "queries.jsonl"),
                "runner_sha256": info["rank_benchmark.py"]["sha256"],
                "input_sha256": {name: info[name]["sha256"] for name in INPUTS},
                "us_legacy_rows_sha256": recipe["reference_us_rows_sha256"]}
    for key, value in expected.items():
        if local.get(key) != value:
            raise ValueError(f"Local summary mismatches requested checkpoint: {key}")
    groups, limits = allocation(args.local_output, args.batches)
    report = {"mode": "live" if args.live else "plan", "region": args.region, "run_id": args.run_id,
              "split": "test", "sdk": SDK_VERSION, "batches": args.batches, "worker_lanes": WORKERS,
              "snapshot": snapshot, "source_files": info, "local_rows_sha256": local["rows_sha256"],
              "pinned_input_and_code_bytes": sum(r["bytes"] for r in info.values()),
              "snapshot_byte_limit": SOURCE_LIMIT, "retained_attempt_limit_bytes": OUTPUT_LIMIT,
              "per_call_output_byte_limits": limits, "summary_export_limit_bytes": shared.SUMMARY_LIMIT,
              "planned_default_size_execs": WORKERS + 1, "reserved_upper_usd": RESERVE_USD,
              "pricing_source": shared.PRICING, "prior_search_estimate_usd": BASE_SPEND,
              "reported_gross_remaining_usd": args.remaining_usd, "retention_assumption_days": 30}
    if not args.live:
        print(json.dumps(report, indent=2))
        return
    if version("archil") != SDK_VERSION:
        cli.error("Use archil==" + SDK_VERSION)
    args.receipt_dir.mkdir(parents=True, exist_ok=False)
    path = args.receipt_dir / "receipt.json"
    attempt = f"{PREFIX}/attempts/{uuid4().hex}"
    report.update(started_utc=shared.utc_now(), attempt=attempt, accepted=False, uploaded_bytes=0,
                  uploaded_files=[], reused_files=[])
    shared.write_json(path, report)
    start = time.monotonic()
    try:
        ledger = HERE / "runs" / "archil-reservations.jsonl"
        report["reservation"] = reserve(ledger, attempt, args.remaining_usd)
        shared.write_json(path, report)
        execute(args, paths, info, groups, limits, report)
    except Exception as exc:
        report.update(error_type=type(exc).__name__, http_status=getattr(exc, "status", None))
        if type(exc) in (RuntimeError, ValueError):
            report["error"] = str(exc)
        raise SystemExit(f"Archil checkpoint incomplete. Inspect {path}") from None
    finally:
        calls = [json.loads(p.read_bytes()) for p in sorted((args.receipt_dir / "calls").glob("*.json"))]
        output_bytes = report.get("attempt_marker_bytes", 0) + sum(c.get("worker", {}).get("published_bytes", 0) for c in calls)
        report.update(ended_utc=shared.utc_now(), elapsed_seconds=time.monotonic() - start,
                      execs_attempted=len(calls), execs_completed=sum(c.get("status") == "completed" for c in calls),
                      observed_peak_worker_commands=shared.peak_concurrency(calls), receipted_output_bytes=output_bytes,
                      attempted_exec_list_usd=len(calls) * shared.EXEC_USD, metered_cost_usd=None)
        if report["accepted"]:
            report["known_egress_payload_bytes"] = (report["summary_export_bytes"] +
                sum(call["returned_output_bytes"] for call in calls))
            report["estimated_gross_usd"] = (report["attempted_exec_list_usd"] +
                shared.storage_month_usd(report["uploaded_bytes"] + output_bytes) +
                report["known_egress_payload_bytes"] * 0.07 / 10**9)
        shared.write_json(path, report)
    print(json.dumps({"accepted": True, "receipt": str(path), "rows_sha256": report["remote_rows_sha256"]}))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "_vm":
        sys.exit(run_in_vm(json.loads(sys.argv[2])))
    main()
