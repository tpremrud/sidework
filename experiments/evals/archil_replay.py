"""Run a bounded serverless writer and a fresh read-only Archil verifier."""

import argparse
from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import io
import json
from pathlib import Path
import platform
import re
import shlex
import tarfile
import time

from archil import Archil, ExecMountSpec


REGION = "aws-us-east-1"
SDK_VERSION = "0.26.1"
COMMAND_LIMIT = 100 * 1024
MAX_ARCHIVE_BYTES = 64 * 1024
HERE = Path(__file__).resolve().parent


def log(**row):
    print(json.dumps({"utc": datetime.now(timezone.utc).isoformat(), **row}, sort_keys=True), flush=True)


def archive(bundle):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name in ("prepare.py", "evaluate.py"):
            tar.add(HERE / name, arcname=name)
        for file in sorted(bundle.rglob("*")):
            if file.is_file() and "__pycache__" not in file.parts:
                tar.add(file, arcname=Path("inputs") / file.relative_to(bundle))
    data = buffer.getvalue()
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError(f"Archive exceeds {MAX_ARCHIVE_BYTES} bytes")
    return data


def call(client, disk, role, command, read_only):
    if len(command.encode()) > COMMAND_LIMIT:
        raise ValueError("Archil command exceeds 100 KiB")
    start = time.monotonic()
    log(event="dispatch", role=role, command_bytes=len(command.encode()),
        read_only=read_only, vcpu_count=2, mem_mib=4096, timeout_seconds=60)
    process = client.exec(
        command=command, disks={"work": ExecMountSpec(disk, read_only=read_only,
                                                       conditional=not read_only)},
        stream=True, vcpu_count=2, mem_size_mib=4096, timeout_seconds=60,
    )
    result = process.wait()
    log(event="exit", role=role, status=result.exit_code, elapsed_s=round(time.monotonic() - start, 4),
        stdout=result.stdout, stderr=result.stderr)
    if result.exit_code != 0:
        raise SystemExit(f"{role} exited {result.exit_code}")
    return result.stdout


def dispatch(args):
    if version("archil") != SDK_VERSION:
        raise ValueError(f"Use archil=={SDK_VERSION}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{5,70}", args.run_id):
        raise ValueError("Use a unique run ID containing lowercase letters, digits or hyphens")
    data = archive(args.bundle)
    encoded = b64encode(data).decode()
    package_hash = sha256(data).hexdigest()
    directory = f"/mnt/archil/work/{args.run_id}"
    stage = (
        "import base64,hashlib,io,os,tarfile,sys;"
        "path,encoded,expected=sys.argv[1:];"
        "data=base64.b64decode(encoded);"
        "assert hashlib.sha256(data).hexdigest()==expected;"
        "os.mkdir(path);"
        "tarfile.open(fileobj=io.BytesIO(data)).extractall(path)"
    )
    stage_command = shlex.join(["python3", "-B", "-c", stage, directory, encoded, package_hash])
    producer = (
        f"set -eu; {stage_command}; cd {directory}; "
        "python3 -B evaluate.py run inputs complete; "
        "python3 -B evaluate.py run inputs omission --omit-abstention; "
        "sha256sum complete/manifest.json omission/manifest.json"
    )
    reader = (
        f"set -eu; cd {directory}; python3 -B --version; "
        "python3 -B evaluate.py verify inputs complete; python3 -B evaluate.py verify inputs omission"
    )
    key = args.key_file.read_text().strip()
    log(event="plan", run_id=args.run_id, region=REGION, sdk=SDK_VERSION, runtime=platform.python_version(),
        disk_name=args.disk_name, calls=2, max_attempts_each=1, retained_cap_bytes=1048576,
        archive_bytes=len(data), archive_sha256=package_hash, conservative_month_cost_usd=0.002)
    with Archil(api_key=key, region=REGION) as client:
        disks = list(client.disks.list(name=args.disk_name))
        if len(disks) != 1:
            raise ValueError(f"Expected one existing disk named {args.disk_name}")
        manifests = call(client, disks[0].id, "writer", producer, False)
        stdout = call(client, disks[0].id, "fresh-reader", reader, True)
    runtime, clean, omission = stdout.splitlines()
    expected_manifests = {name.split("/")[0]: hash_ for hash_, name in map(str.split, manifests.splitlines())}
    for name, row in (("complete", json.loads(clean)), ("omission", json.loads(omission))):
        if row["manifest_sha256"] != expected_manifests[name]:
            raise ValueError(f"Producer and reader disagree about {name} manifest")
        local = json.loads((args.local / f"{name}-report.json").read_bytes())
        if row != local:
            raise ValueError(f"Local and Archil reader reports differ for {name}")
    log(event="verified", run_id=args.run_id, reader_runtime=runtime, reports_match_local=True,
        manifest_sha256=expected_manifests)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("local", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("--disk-name", required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    dispatch(parser.parse_args())
