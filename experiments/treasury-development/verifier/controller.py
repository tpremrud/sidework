"""Freeze review inputs, rehearse locally, or dispatch a single post-producer verifier."""

import argparse
import json
import shlex
import sys
from pathlib import Path
from uuid import uuid4

from verify_worker import FREEZE_SHAS, GRADE_SHA, digest, read, require, sha, verify

HERE = Path(__file__).resolve().parent
GROUPS = tuple(FREEZE_SHAS)


def save(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )


def prepare(evidence, ratings, blind, folder, prefix):
    bundle = folder / "review"
    bundle.mkdir(parents=True)
    review_files = {}
    locations = {
        k: ratings / k for k in ("records.json", "r1.json", "r2.json", "scores.json")
    }
    locations.update({k: blind / k for k in ("blind-map.json", "reader-packet.json")})
    if (ratings / "adj.json").exists():
        locations["adj.json"] = ratings / "adj.json"
    for name, src in locations.items():
        blob = src.read_bytes()
        review_files[name] = sha(blob)
        (bundle / name).write_bytes(blob)
    grade = (evidence / "grade-frozen.py").read_bytes()
    require(sha(grade) == GRADE_SHA, "frozen grader changed")
    (bundle / "grade.py").write_bytes(grade)
    (bundle / "verify_worker.py").write_bytes((HERE / "verify_worker.py").read_bytes())
    other_boots = []
    for receipt in (evidence / "smoke/receipts").glob("*.json"):
        r = read(receipt)
        if r.get("exit") == 0:
            other_boots.append(json.loads(r["stdout"])["boot_id"])
    metadata = {"groups": {}, "review_files": review_files, "other_boots": other_boots}
    cloud_mounts = {}
    for group in GROUPS:
        source = evidence / group
        freeze = (source / "freeze.json").read_bytes()
        frozen = json.loads(freeze)
        require(
            sha(freeze) == FREEZE_SHAS[group] and frozen["group"] == group,
            "wrong prespecified freeze",
        )
        (bundle / (group + "-freeze.json")).write_bytes(freeze)
        ns = read(source / "namespace.json")
        snapshot, outputs = ns["snapshot"], ns["outputs"]
        require(snapshot == prefix + "/freeze/" + sha(freeze), group + " snapshot path")
        suffix = outputs.removeprefix(prefix + "/outputs/" + group + "-")
        require(suffix.isdigit() and outputs.endswith(suffix), group + " output path")
        cloud_mounts[group + "inputs"] = (snapshot, False)
        cloud_mounts[group + "outputs"] = (outputs, False)
        (folder / (group + "inputs")).symlink_to(
            source.resolve(), target_is_directory=True
        )
        output_dir = folder / (group + "outputs")
        output_dir.mkdir()
        require(
            (source / "meter-after.json").is_file(), group + " group has not closed"
        )
        bindings = {}
        for case, arm in frozen["schedule"]:
            key = case + "-" + arm
            out_file = source / "answers" / (key + ".json")
            receipt = read(source / "receipts" / (key + ".json"))
            require(
                "returned_ns" in receipt and receipt["state"] != "submitted",
                key + " unterminated",
            )
            mounts = dict(
                common=[snapshot + "/common", False],
                input=[snapshot + "/cases/" + case, False],
                weights=[prefix + "/model", False],
                output=[outputs + "/" + key, True],
            )
            if arm != "A":
                mounts["memory"] = [snapshot + "/notes/" + arm, False]
            require(
                receipt["mounts"] == mounts and receipt["egress"] == "deny",
                key + " producer isolation",
            )
            require(
                receipt["command"] == "python3 -B /mnt/archil/common/model_worker.py",
                key + " unexpected producer command",
            )
            success = receipt.get("exit") == 0
            stdout = json.loads(receipt["stdout"]) if success else None
            export_sha = sha(out_file.read_bytes()) if out_file.is_file() else None
            if success:
                require(
                    export_sha is not None and export_sha == stdout["sha256"],
                    key + " missing or corrupt export",
                )
            else:
                require(export_sha is None, key + " failed VM has local export")
            raw_dir = output_dir / key
            raw_dir.mkdir()
            if out_file.is_file():
                (raw_dir / "result.json").symlink_to(out_file.resolve())
            bindings[key] = {
                "successful_vm": success,
                "stdout": stdout,
                "export_sha": export_sha,
                "state": receipt["state"],
                "exit": receipt.get("exit"),
                "receipt_sha256": sha(
                    (source / "receipts" / (key + ".json")).read_bytes()
                ),
            }
        metadata["groups"][group] = {"cases": bindings}
    save(bundle / "manifest.json", metadata)
    return bundle, cloud_mounts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["local", "archil"])
    p.add_argument(
        "--evidence", type=Path, default=Path("/private/tmp/treasury191-evidence")
    )
    p.add_argument(
        "--ratings", type=Path, default=Path("/private/tmp/treasury191-ratings")
    )
    p.add_argument("--blind", type=Path, help="defaults to RATINGS/blind")
    p.add_argument(
        "--provider-code", type=Path, default=Path("/private/tmp/treasury191-code")
    )
    p.add_argument(
        "--output", type=Path, required=True, help="new directory for evidence"
    )
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    root = args.output / "mount-rehearsal"
    root.mkdir()
    prefix = "sidework-five-task-development-20261211"
    bundle, mounts = prepare(
        args.evidence, args.ratings, args.blind or args.ratings / "blind", root, prefix
    )
    # Exercise every comparison against local exports before making a provider call.
    rehearsal = verify(root, str(uuid4()))
    rehearsal.update(execution="local rehearsal", boot_id=None)
    save(args.output / "local-precheck.json", rehearsal)
    print("Local score and export precheck passed.", flush=True)
    if args.mode == "local":
        return 0
    sys.path.insert(0, str(args.provider_code.resolve()))
    from preflight import snapshot
    from provider import PREFIX, client, existing_disk, vm

    require(PREFIX == prefix, "provider namespace differs")
    before = snapshot()
    save(args.output / "meter-before.json", before)
    # Same conservative shared-account ledger and pending reservations as producer dispatcher.
    require(
        before["sidework_disk_exists"]
        and before["credits"] >= 1.60
        and before["gross"] + 23 + 0.20 + 0.10 + 1.60 <= 30,
        "shared ledger headroom",
    )
    hashes = {f.name: sha(f.read_bytes()) for f in bundle.iterdir() if f.is_file()}
    staged = PREFIX + "/verifier/" + digest(hashes)
    mounts["review"] = (staged, False)
    require(
        all(not writable for path, writable in mounts.values()),
        "verifier mounts must be read-only",
    )
    checks = [h + "  /mnt/archil/review/" + name for name, h in hashes.items()]
    cmd = (
        "printf '%s\\n' "
        + " ".join(shlex.quote(s) for s in checks)
        + " | sha256sum -c - >/dev/null && python3 -B /mnt/archil/review/verify_worker.py"
    )
    save(
        args.output / "staging.json",
        {"files": hashes, "mounts": mounts, "post_producer": True},
    )
    with client() as c:
        disk = existing_disk(c)
        for name, h in hashes.items():
            src = (bundle / name).read_bytes()
            require(sha(src) == h, "staging bytes changed")
            disk.put_object(staged + "/" + name, src)
        receipt = vm(
            c, disk, cmd, mounts, args.output / "receipt.json", cores=2, memory=4096
        )
    if receipt.get("exit") == 0:
        out = json.loads(receipt["stdout"])
        require(out.get("verified") is True, "VM returned no verification")
        for k in (
            "core_score_sha256",
            "counts",
            "dispositions_and_full_pass",
            "reader_agreement",
        ):
            require(
                out[k] == rehearsal[k], "VM result differs from local precheck: " + k
            )
        save(args.output / "verification.json", out)
        print("Fresh read-only VM verified", out["counts"], flush=True)
    else:
        print("VM verification incomplete. See receipt.json.", flush=True)
    save(args.output / "meter-after.json", snapshot())
    return 0 if receipt.get("exit") == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
