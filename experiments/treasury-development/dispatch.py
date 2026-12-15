"""Freeze and dispatch either one regression smoke, 40 development outputs, or four diagnostics."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import random
import time

from preflight import snapshot
from provider import PREFIX, WEIGHTS, FILES, client, existing_disk, save, vm
from public_tasks import question

HERE = Path(__file__).parent
GROUPS = {
    "smoke": [("october", "2024-10-08", [3], ["A"])],
    "pilot": [
        ("dev1", "2024-06-12", range(1, 6), "ABCD"),
        ("dev2", "2025-04-16", range(1, 6), "ABCD"),
    ],
    "diagnostic": [("diag", "MASKED-DAY", [4], "ABCD")],
}


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def freeze(args):
    args.output.mkdir(parents=True, exist_ok=False)
    seq = []
    blobs = {}
    groups = GROUPS[args.group]
    for marker, date, tasks, arms in groups:
        for task in tasks:
            key = f"{marker}-t{task}"
            p = json.loads((args.packets / date / f"task-{task}.json").read_bytes())
            payload = {
                "packet": p,
                "question": question(p, gross_claim=marker != "dev2"),
            }
            blobs["cases/" + key + "/request.json"] = (
                json.dumps(payload, sort_keys=True, ensure_ascii=False) + "\n"
            ).encode()
            seq.extend((key, arm) for arm in arms)
    random.Random(191).shuffle(seq)
    blobs["common/model_worker.py"] = (HERE / "model_worker.py").read_bytes()
    for arm in "BCD":
        if args.group != "smoke":
            blobs[f"notes/{arm}/note.md"] = (args.notes / (arm + ".md")).read_bytes()
    for name, blob in blobs.items():
        dest = args.output / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(blob)
    save(
        args.output / "freeze.json",
        {
            "group": args.group,
            "schedule": seq,
            "sha256": {k: sha(v) for k, v in blobs.items()},
            "weights": FILES,
            "cpu": 4,
            "memory_mib": 8192,
            "max_new_tokens": 1200,
            "model_context": 8192,
            "temp": 0,
            "seed": 191,
            "concurrency": 4,
            "gold_mount": False,
            "tool": "Optional neutral signed-integer arithmetic; every packet row is shown, no row retrieval tool.",
            "sampling": "Two prespecified development dates only; none drawn for holdout.",
            "primary": "B versus A, 10 matched cases, two date clusters",
            "dispatch_sha256": sha(Path(__file__).read_bytes()),
        },
    )


def dispatch(args):
    root = args.output
    manifest = json.loads((root / "freeze.json").read_bytes())
    group = manifest["group"]
    expected = {"smoke": 1, "pilot": 40, "diagnostic": 4}[group]
    schedule = manifest["schedule"]
    if len(set(map(tuple, schedule))) != expected or len(schedule) != expected:
        raise ValueError("Unexpected group size")
    if manifest["dispatch_sha256"] != sha(Path(__file__).read_bytes()):
        raise ValueError("Frozen dispatch mismatch")
    blobs = {name: (root / name).read_bytes() for name in manifest["sha256"]}
    if any(sha(data) != manifest["sha256"][name] for name, data in blobs.items()):
        raise ValueError("Frozen inputs differ")
    receipt_dir = root / "receipts"
    receipt_dir.mkdir(exist_ok=False)
    raw_dir = root / "answers"
    raw_dir.mkdir(exist_ok=False)
    budget = snapshot()
    save(root / "meter-before.json", budget)
    if (
        not budget["sidework_disk_exists"]
        or budget["credits"] < 1.60
        or budget["gross"] + 23 + 0.20 + 0.10 + 1.60 > 30
    ):
        raise RuntimeError("Insufficient budget headroom")
    safe = PREFIX + "/freeze/" + sha((root / "freeze.json").read_bytes())
    out = PREFIX + "/outputs/" + group + "-" + str(time.time_ns())
    save(root / "namespace.json", {"snapshot": safe, "outputs": out})
    with client() as c:
        d = existing_disk(c)
        for name, blob in blobs.items():
            d.put_object(safe + "/" + name, blob)

        def work(pair):
            case, arm = pair
            key = case + "-" + arm
            dst = out + "/" + key
            d.put_object(dst + "/allocated", b"")
            mounts = {
                "common": (safe + "/common", False),
                "input": (safe + "/cases/" + case, False),
                "weights": (WEIGHTS, False),
                "output": (dst, True),
            }
            if arm != "A":
                mounts["memory"] = (safe + "/notes/" + arm, False)
            r = vm(
                c,
                d,
                "python3 -B /mnt/archil/common/model_worker.py",
                mounts,
                receipt_dir / (key + ".json"),
            )
            if r.get("exit") != 0:
                return [key, "provider_error"]
            raw = d.get_object(dst + "/result.json")
            observed = json.loads(r["stdout"])
            if sha(raw) != observed["sha256"]:
                raise ValueError("Export hash mismatch")
            (raw_dir / (key + ".json")).write_bytes(raw)
            return [key, observed["error"]]

        with ThreadPoolExecutor(4) as pool:
            for item in pool.map(work, schedule):
                print(json.dumps(item), flush=True)
    save(root / "meter-after.json", snapshot())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["freeze", "dispatch"])
    p.add_argument("group", choices=GROUPS)
    p.add_argument("output", type=Path)
    p.add_argument("--packets", type=Path)
    p.add_argument("--notes", type=Path)
    args = p.parse_args()
    (freeze if args.action == "freeze" else dispatch)(args)
