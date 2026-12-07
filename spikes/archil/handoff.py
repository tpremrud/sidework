"""Probe one completed writer followed by a fresh reader. Run with --help."""

import argparse
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import secrets
import shlex
import subprocess
import sys
import tempfile
from uuid import uuid4


WORKER = Path(__file__).with_name("worker.py")
SDK_VERSION = "0.26.0"


def local(role, attempt, *args):
    result = subprocess.run(
        [sys.executable, str(WORKER), role, str(attempt), *args],
        capture_output=True, text=True, timeout=30,
    )
    return result.returncode, result.stdout, result.stderr


def live_runner(client, disk_id, observations):
    from archil import ExecMountSpec

    def run(role, attempt, *args):
        command = shlex.join(["python3", "-c", WORKER.read_text(), role, str(attempt), *args])
        mount = ExecMountSpec(disk_id, read_only=True) if role == "consume" else ExecMountSpec(disk_id, conditional=True)
        started = datetime.now(timezone.utc).isoformat()
        result = client.exec(command=command, disks={"workspace": mount})
        observations.append({
            "role": role, "start_utc": started,
            "response_utc": datetime.now(timezone.utc).isoformat(),
            "exit_code": result.exit_code, "service_total_ms": result.timing.total_ms,
            "service_queue_ms": result.timing.queue_ms, "service_execute_ms": result.timing.execute_ms,
        })
        return result.exit_code, result.stdout, result.stderr

    return run


def handoff(run, attempt, payload):
    code, _, error = run("produce", attempt, payload)
    if code:
        raise RuntimeError(f"writer exited {code}: {error.strip()}")
    code, stdout, error = run("consume", attempt)
    if code:
        raise RuntimeError(f"reader exited {code}: {error.strip()}")
    expected = {"sha256": hashlib.sha256(payload.encode()).hexdigest(), "count": 3, "sum": 42}
    actual = json.loads(stdout)
    if actual != expected:
        raise ValueError(f"unexpected reader result: {actual}")
    return actual


def expect_rejection(attempt, reason):
    code, stdout, stderr = local("consume", attempt)
    if code != 1 or stdout or stderr.strip() != reason:
        raise RuntimeError(f"unexpected rejection: {code}, {stdout!r}, {stderr!r}")
    return reason


def probe_local(run_id, payload):
    with tempfile.TemporaryDirectory() as root:
        partial = Path(root) / f"{run_id}-attempt-1"
        code, _, _ = local("interrupt", partial, payload)
        if code != 41 or (partial / "records.json").read_text() != payload:
            raise RuntimeError("injection failed to leave the intended partial artifact")
        partial_reason = expect_rejection(partial, "no manifest")
        retry = Path(root) / f"{run_id}-attempt-2"
        accepted = handoff(local, retry, payload)
        data = retry / "records.json"
        data.write_bytes(data.read_bytes().replace(b"17", b"18", 1))
        corrupt_reason = expect_rejection(retry, "manifest mismatch")
        return {"before_manifest": partial_reason, "fresh_attempt_result": accepted, "same_length_corruption": corrupt_reason}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("local", "live"))
    mode = parser.parse_args().mode
    run_id = f"sidework-d0-{uuid4().hex}"
    payload = json.dumps({"values": [17, 10, 15], "nonce": secrets.token_hex(16)})
    metadata = {"mode": mode, "run": run_id, "controller_python": platform.python_version()}
    if mode == "local":
        print(json.dumps({**metadata, **probe_local(run_id, payload)}, indent=2))
        return
    required = ("ARCHIL_API_KEY", "ARCHIL_REGION", "SIDEWORK_ARCHIL_DISK_ID")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        sys.exit("Live probe needs " + ", ".join(missing))
    from archil import Archil

    if version("archil") != SDK_VERSION:
        sys.exit(f"Use archil=={SDK_VERSION} for this probe")
    disk_id = os.environ["SIDEWORK_ARCHIL_DISK_ID"]
    if not disk_id.startswith("dsk-"):
        sys.exit("Use an existing disk ID (dsk-...)")
    region = os.environ["ARCHIL_REGION"]
    attempt = Path("/mnt/archil/workspace") / run_id
    print(json.dumps({**metadata, "phase": "submitting", "region": region, "sdk": SDK_VERSION}), flush=True)
    observations = []
    with Archil(region=region) as client:
        result = handoff(live_runner(client, disk_id, observations), attempt, payload)
    print(json.dumps({**metadata, "region": region, "sdk": SDK_VERSION, "phase": "verified",
                      "worker_sha256": hashlib.sha256(WORKER.read_bytes()).hexdigest(),
                      "calls": observations, "result": result}))


if __name__ == "__main__":
    main()
