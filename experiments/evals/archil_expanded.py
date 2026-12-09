"""Stage the verified holdout on the existing Disk and open it on fresh compute."""

import argparse
from hashlib import sha256
from importlib.metadata import version
import io
import json
from pathlib import Path
import re
import shlex
import tarfile
import time

from archil import Archil

from archil_replay import HERE, REGION, SDK_VERSION, call, log
from expanded import VARIANTS, METRIC, compare_reports, TOKEN_F1_TOLERANCE
from prepare import BFCL_SCORER


MAX_ARCHIVE = 12 * (1024 ** 2)
BATCH_BOUND_USD = 0.01


def pack(bundle, results):
    value = io.BytesIO()
    with tarfile.open(fileobj=value, mode="w:gz") as archive:
        files = {HERE / filename: filename for filename in
                 ("expanded.py", "expanded_policies.py", "evaluate.py", "prepare.py")}
        for name in ("cases.jsonl", "sources.json", "vendor/evaluate-v2.0.py",
                     *[f"vendor/{name}" for name in BFCL_SCORER]):
            files[bundle / name] = f"holdout/{name}"
        for name in ("selection.json", "inference.json"):
            files[results / name] = name
        for attempt in ("complete", "omission"):
            files[results / attempt / "manifest.json"] = f"{attempt}/manifest.json"
            for suite in METRIC:
                for variant in VARIANTS:
                    filename = f"{suite}-{variant}.jsonl.gz"
                    name = f"{attempt}/{filename}"
                    files[results / name] = name
        for path, name in files.items():
            if not path.is_file() or path.is_symlink():
                raise ValueError(f"Stage requires regular artifact: {path}")
            archive.add(path, arcname=name, recursive=False)
    data = value.getvalue()
    if len(data) > MAX_ARCHIVE:
        raise ValueError("Archive exceeds cost guard")
    return data


def confirm_stdout(stdout, results):
    verified, python_version, inference_file, clean, omission = stdout.splitlines()
    if not verified.endswith(": OK"):
        raise ValueError("Fresh worker failed archive integrity check")
    inference_digest = inference_file.split()[0]
    delta = 0.0
    for name, raw in (("complete", clean), ("omission", omission)):
        observed = json.loads(raw)
        expected = json.loads((results / f"{name}-report.json").read_bytes())
        delta = max(delta, compare_reports(observed, expected))
        if observed["stored_inference_sha256"] != inference_digest:
            raise ValueError(f"Fresh report or raw inference digest differs for {name}")
    return {"runtime": python_version, "reports_match_local": True,
            "verified_inference_sha256": inference_digest, "largest_token_f1_delta": delta,
            "token_f1_absolute_tolerance": TOKEN_F1_TOLERANCE}


def dispatch(bundle, results, run_id, disk_name, key_file):
    if version("archil") != SDK_VERSION:
        raise ValueError(f"Use archil=={SDK_VERSION}")
    if not re.fullmatch(r"sidework-evals-expanded-[a-z0-9-]{8,60}", run_id):
        raise ValueError("Use a unique expanded run prefix")
    data = pack(bundle, results)
    digest = sha256(data).hexdigest()
    object_key = f"{run_id}/holdout-replay.tar.gz"
    staged = f"/mnt/archil/work/{object_key}"
    script = (
        "set -eu; "
        f"echo {shlex.quote(digest + '  ' + staged)} | sha256sum -c; "
        "work=$(mktemp -d); cd \"$work\"; "
        f"tar -xzf {shlex.quote(staged)}; "
        "python3 -B --version; sha256sum inference.json; "
        "python3 -B expanded.py verify holdout selection.json complete; "
        "python3 -B expanded.py verify holdout selection.json omission"
    )
    log(event="plan", run_id=run_id, sdk=SDK_VERSION, region=REGION, disk_name=disk_name,
        writes=1, compute_calls=1, retry_count=0, estimated_call_cost_usd=0.00005,
        gross_bound_usd=BATCH_BOUND_USD, archive_bytes=len(data), archive_sha256=digest,
        retained_cap_bytes=MAX_ARCHIVE, reserve_usd=8)
    key = key_file.read_text().strip()
    with Archil(api_key=key, region=REGION) as client:
        disks = list(client.disks.list(name=disk_name))
        if len(disks) != 1:
            raise ValueError(f"Expected one existing Disk named {disk_name}")
        disk, = disks
        start = time.monotonic()
        log(event="stage-dispatch", object_key=object_key, bytes=len(data))
        disk.put_object(object_key, data, content_type="application/gzip", multipart_threshold=MAX_ARCHIVE)
        log(event="staged", object_key=object_key, elapsed_s=round(time.monotonic() - start, 4))
        stdout = call(client, disk.id, "fresh-reader", script, True)
    log(event="verified", run_id=run_id, **confirm_stdout(stdout, results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("run_id")
    parser.add_argument("--disk-name", required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    args = parser.parse_args()
    dispatch(args.bundle, args.results, args.run_id, args.disk_name, args.key_file)
