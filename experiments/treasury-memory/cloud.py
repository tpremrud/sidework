"""Dispatch a bounded experiment on an existing Archil Disk and export its receipts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import time
from uuid import uuid4

from archil import Archil, ExecMountSpec, SandboxNetwork, SandboxEgressPolicy

MODEL_SHA = "fffa2c856422c743e572e3e926b191708ade54ff2fbb71b4c302648ce0f8d143"
ROOT = "sidework-treasury-20261210"
HERE = Path(__file__).parent


def sha(b):
    return hashlib.sha256(b).hexdigest()


def put(disk, key, data):
    disk.put_object(key, data)


def run(args):
    token = (Path.home() / ".config/sidework/archil-api-key").read_text().strip()
    args.receipts.mkdir(parents=True, exist_ok=True)
    with Archil(api_key=token, region="aws-us-east-1", max_throttle_wait=0) as client:
        (disk,) = [
            d for d in client.disks.list(name="sidework-d0") if d.name == "sidework-d0"
        ]

        def mount(path, writable=False):
            return ExecMountSpec(
                disk.id, subdirectory=path, read_only=not writable, conditional=writable
            )

        modeldir = ROOT + "/weights/" + MODEL_SHA

        def call(name, command, mounts):
            path = attempt_dir / (name + ".json")
            row = {
                "name": name,
                "command": command,
                "submitted_ns": time.time_ns(),
                "disk": disk.id,
                "mounts": {k: [v.subdirectory, v.read_only] for k, v in mounts.items()},
                "state": "submitted",
            }
            path.write_text(json.dumps(row, indent=2))
            try:
                proc = client.exec(
                    command=command,
                    disks=mounts,
                    stream=True,
                    timeout_seconds=270,
                    network=SandboxNetwork(egress=SandboxEgressPolicy(default="deny")),
                )
                res = proc.wait()
                row.update(
                    state=res.status,
                    exit_code=res.exit_code,
                    stdout=res.stdout[-3500:],
                    stderr=res.stderr[-1500:],
                )
            except Exception as exc:
                row.update(
                    state="error",
                    error=type(exc).__name__,
                    http_status=getattr(exc, "status", None),
                )
            finally:
                row["returned_ns"] = time.time_ns()
                path.write_text(json.dumps(row, indent=2) + "\n")
            return row

        attempt_dir = args.receipts / (args.action + "-" + uuid4().hex[:10])
        attempt_dir.mkdir()
        if args.action == "stage":
            raw = args.model.read_bytes()
            if len(raw) != 705583133 or sha(raw) != MODEL_SHA:
                raise ValueError("Invalid model")
            if disk.head_object(modeldir + "/model") is None:
                put(disk, modeldir + "/model", raw)
            command = "cp /mnt/archil/weights/model /tmp/q && chmod 755 /tmp/q && HOME=/tmp /bin/sh /tmp/q --cli --gpu disable -ngl 0 -t 2 --temp 0 --seed 190 -n 2 --no-display-prompt --grammar 'root ::= \"ok\"' -p 'Return ok.'"
            row = call("smoke", command, {"weights": mount(modeldir)})
            print(
                attempt_dir,
                row["state"],
                row.get("exit_code"),
                row.get("stdout"),
                row.get("stderr", "")[-600:],
            )
            return
        phase = args.phase
        frozen = json.loads((phase / "freeze.json").read_text())
        hashes = frozen["sha256"]

        def read(key):
            data = (phase / key).read_bytes()
            if sha(data) != hashes[key]:
                raise ValueError("Freeze mismatch " + key)
            return data

        if not 1 <= len(frozen["cases"]) <= 10:
            raise ValueError("Case limit")
        if any(p.is_file() for p in (phase / "inputs").glob("*gold*")):
            raise ValueError("Unexpected worker input")
        prefix = ROOT + "/frozen/" + sha((phase / "freeze.json").read_bytes())
        output = ROOT + "/attempts/" + attempt_dir.name
        for name in ["worker.py", "question.md"]:
            put(disk, prefix + "/common/" + name, read(name))
        put(disk, prefix + "/memory/runbook.md", read("runbook.md"))
        for case in frozen["cases"]:
            put(
                disk,
                prefix + "/inputs/" + case + "/case.json",
                read("inputs/" + case + ".json"),
            )
        # Both arms use the same case and model. Alternate which arm is submitted first.
        workers = [
            (arm, c)
            for i, c in enumerate(frozen["cases"])
            for arm in (("book", "base") if i % 2 else ("base", "book"))
        ]

        def execute(pair):
            arm, case = pair
            path = output + "/" + arm + "/" + case
            put(disk, path + "/allocated", b"")
            mounts = {
                "data": mount(prefix + "/inputs/" + case),
                "common": mount(prefix + "/common"),
                "weights": mount(modeldir),
                "out": mount(path, True),
            }
            if arm == "book":
                mounts["memory"] = mount(prefix + "/memory")
            return call(
                arm + "-" + case, "python3 -B /mnt/archil/common/worker.py", mounts
            )

        if (
            sum(
                1
                for p in args.receipts.glob("*/*.json")
                if p.name not in ("results.json", "scores.json")
            )
            + len(workers)
            + 1
            > 80
        ):
            raise ValueError("Reserved 80-call limit")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(execute, workers))
        # Publish independent source truth only after producer calls have returned. No producer mounts it.
        for name in ["gold.json", "verifier.py"]:
            put(disk, prefix + "/grade/" + name, read(name))
        row = call(
            "verify",
            "python3 -B /mnt/archil/grade/verifier.py",
            {"attempt": mount(output), "grade": mount(prefix + "/grade")},
        )
        # Verify the same exported raw bytes independently on the controller.
        results = {}
        for arm, case in workers:
            key = output + "/" + arm + "/" + case + "/answer.json"
            if disk.head_object(key):
                results[arm + "/" + case] = json.loads(disk.get_object(key))
        (attempt_dir / "results.json").write_text(json.dumps(results, indent=2) + "\n")
        import subprocess
        import sys

        verified = subprocess.check_output(
            [
                sys.executable,
                str(phase / "verifier.py"),
                str(phase / "gold.json"),
                str(attempt_dir / "results.json"),
            ],
            text=True,
        ).strip()
        if row.get("exit_code") != 0 or json.loads(row["stdout"]) != json.loads(
            verified
        ):
            raise RuntimeError("Independent scores disagree")
        (attempt_dir / "scores.json").write_text(
            json.dumps(json.loads(verified), indent=2) + "\n"
        )
        print(attempt_dir, verified)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["stage", "trial"])
    p.add_argument("receipts", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--phase", type=Path)
    run(p.parse_args())
