"""Read-only inputs and bounded serverless execution on the existing experiment Disk."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import time
from archil import Archil, ExecMountSpec, SandboxEgressPolicy, SandboxNetwork

PREFIX = "sidework-five-task-development-20261211"
WEIGHTS = PREFIX + "/model"
MODEL = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
FILES = {
    "llamafile": "5f75c5bb5b4b120e27a8f964d95fab3ccb994099909d6ee512a06b7c33bcdea2",
    MODEL: "dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db",
    MODEL.replace(
        "00001", "00002"
    ): "539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a",
}


def client():
    return Archil(
        api_key=(Path.home() / ".config/sidework/archil-api-key").read_text().strip(),
        region="aws-us-east-1",
        timeout=310,
        max_throttle_wait=0,
    )


def existing_disk(c):
    (d,) = [d for d in c.disks.list(name="sidework-d0") if d.name == "sidework-d0"]
    return d


def read_mount(d, key, writable=False):
    return ExecMountSpec(
        d.id, subdirectory=key, read_only=not writable, conditional=writable
    )


def save(p, x):
    p.write_text(json.dumps(x, indent=2, ensure_ascii=False) + "\n")


def vm(c, d, command, paths, receipt, cores=4, memory=8192):
    if receipt.exists():
        raise FileExistsError(receipt)
    mounts = {k: read_mount(d, path, rw) for k, (path, rw) in paths.items()}
    record = {
        "submitted_ns": time.time_ns(),
        "mounts": paths,
        "vcpu": cores,
        "mib": memory,
        "timeout_s": 285,
        "egress": "deny",
        "state": "submitted",
        "command": command,
    }
    save(receipt, record)
    try:
        proc = c.exec(
            command=command,
            disks=mounts,
            stream=True,
            vcpu_count=cores,
            mem_size_mib=memory,
            timeout_seconds=285,
            network=SandboxNetwork(egress=SandboxEgressPolicy(default="deny")),
        )
        result = proc.wait()
        record.update(
            state=result.status,
            exit=result.exit_code,
            stdout=result.stdout[-16000:],
            stderr=result.stderr[-2400:],
        )
    except Exception as exc:
        record.update(
            state="error",
            error=type(exc).__name__,
            http_status=getattr(exc, "status", None),
        )
    finally:
        record["returned_ns"] = time.time_ns()
        save(receipt, record)
    return record


def stage_file(d, path):
    with path.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    if actual != FILES[path.name]:
        raise ValueError("Unexpected artifact digest: " + path.name)
    key = f"{WEIGHTS}/{path.name}"
    old = d.head_object(key)
    if old:
        if old.size != path.stat().st_size:
            raise ValueError("Existing object size mismatch")
        return
    size = path.stat().st_size
    block = 32 * 1024 * 1024
    upload = d.multipart.create(key)

    def part(index):
        with path.open("rb") as f:
            f.seek(index * block)
            return d.multipart.upload_part(
                key, upload.upload_id, index + 1, f.read(block)
            )

    try:
        with ThreadPoolExecutor(4) as pool:
            parts = list(pool.map(part, range((size + block - 1) // block)))
        d.multipart.complete(key, upload.upload_id, parts)
    except BaseException:
        if d.head_object(key) is None:
            d.multipart.abort(key, upload.upload_id)
        raise


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("assets", type=Path)
    p.add_argument("receipt", type=Path)
    a = p.parse_args()
    with client() as c:
        d = existing_disk(c)
        for name in FILES:
            stage_file(d, a.assets / name)
        import shlex

        checks = " && ".join(
            "echo "
            + shlex.quote(v + "  /mnt/archil/weights/" + k)
            + " | sha256sum -c -"
            for k, v in FILES.items()
        )
        cmd = (
            checks
            + " && cp /mnt/archil/weights/llamafile /tmp/q && chmod 755 /tmp/q && HOME=/tmp /bin/sh /tmp/q --cli --gpu disable -ngl 0 -m /mnt/archil/weights/"
            + MODEL
            + " -t 4 -c 2048 -b 128 --temp 0 --seed 191 -n 4 --no-display-prompt --grammar 'root ::= \"ok\"' -p 'Return ok.'"
        )
        r = vm(c, d, cmd, {"weights": (WEIGHTS, False)}, a.receipt)
        print(
            r["state"],
            r.get("exit"),
            r.get("stdout", "")[-390:],
            r.get("stderr", "")[-250:],
        )
        raise SystemExit(r.get("exit", 1))
