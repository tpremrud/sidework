"""Explicit operator setup and teardown. No staging from a YAML preview or UI launch."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys

from experiment_catalog import CAP, NOTE, NOTE_HASH, PRODUCER, VERIFIER, pinned
from experiment_disk import Vault
from experiment_plan import plan, require
from experiment_release import Release, read_private
from experiment_transport import call, connection
from worker import digest, encoded


def preflight(manifest, assets):
    files = {}
    require(assets.is_dir() and assets.resolve() == assets, "Choose an absolute asset folder without links")
    for name, checksum in manifest["assets"].items():
        path = assets / name
        require(path.is_file() and not path.is_symlink(), "Missing model or runtime")
        with path.open("rb") as handle:
            require(hashlib.file_digest(handle, "sha256").hexdigest() == checksum, "Model or runtime hash changed")
        files["model/" + name] = (path, path.stat().st_size, checksum)
    # Reserve space before touching the Disk for each small request, output and verifier input.
    ceiling = sum(f[1] for f in files.values()) + (5 + 3 * manifest["jobs"]) * CAP["keep_bytes"]
    require(ceiling <= CAP["max_bytes"], "Cannot fit the assets and outputs in this reservation")
    return files


def checks(hashes, after):
    lines = []
    for key, sha in sorted(hashes.items()):
        require(re.fullmatch("[0-9a-f]{64}", sha) and re.fullmatch("[a-zA-Z0-9_-]+/[a-zA-Z0-9._-]+", key),
                "Invalid checksum entry")
        lines.append(shlex.quote(sha + "  /mnt/archil/" + key))
    require(lines, "Missing checksums")
    return "printf '%s\\n' " + " ".join(lines) + " | sha256sum -c - >/dev/null && " + after


def stage(client, vault, files):
    release = vault.release
    manifest = release.manifest
    contents = {
        "runner/producer.py": PRODUCER.read_bytes(), "verify/verifier.py": VERIFIER.read_bytes(),
        "note/analyst.md": pinned(Path(manifest["reads"][0]).parent, NOTE, NOTE_HASH),
    }
    for name, role in zip(contents, ("runner", "grader", "note")):
        require(digest(contents[name]) == manifest["hashes"][role], "Runner or verification inputs changed")
    vault.start()
    # Cleanup only needs this owner-only snapshot, even if the YAML or runtime changes.
    with release.update() as state:
        state["plan"] = manifest
    for name, data in contents.items():
        vault.put(name, data)
    for name, (path, size, checksum) in files.items():
        release.fresh()
        vault.upload(name, path, size, checksum)
    hashes = {name: digest(raw) for name, raw in contents.items()}
    hashes.update({name: entry[2] for name, entry in files.items()})
    command = checks(hashes, "printf verified")
    paths = {folder: folder for folder in ("runner", "verify", "model", "note")}
    require(call(client, vault.disk, release, "stage", command, paths) == "verified", "Staging check failed")
    release.transition("staging", "ready")


def recovery(expected):
    filename = os.environ.get("SIDEWORK_EXPERIMENT_RELEASE")
    require(filename, "Check the release location")
    path = Path(filename)
    require(path.is_absolute() and path.name == "release.json" and path.resolve() == path,
            "Check the release location")
    snapshot = read_private(path.with_name("ledger.json"))["plan"]
    require(snapshot["digest"] == expected, "Check the approved plan")
    release = Release(snapshot, cleanup=True)
    release.read()
    return release


def authorize_readback(release, operation, reviewed):
    """Operator action only after separate approval of this exact incident. Makes no provider calls."""
    release.fresh()
    require(len(release.manifest["case_ids"]) == 1 and operation in ("verify-0", "confirm-receipt"),
            "This operation cannot be repeated")
    with Vault(None, release).session(), release.update() as state:
        release.consistent(state)
        call = state["calls"].get(operation, {})
        require(state["phase"] == "claimed" and call.get("started") and call["status"] in ("running", "unknown")
                and operation + "-readback" not in state["calls"], "Check the confirmed start")
        require(release.incident(operation) == reviewed, "Review this specific lost response")
        last = datetime.fromisoformat(call.get("returned", call["started"]))
        require((datetime.now(timezone.utc) - last).total_seconds() >= 310, "Wait for the enforced worker deadline")
        call.update(prior=call["status"], status="expired-read", reviewed=reviewed)


def summary(release):
    state = release.read()
    calls = state["calls"]
    return {"phase": state["phase"], "execs": len(calls), "units_reserved": 2 * len(calls),
            "status": {key: item["status"] for key, item in calls.items()},
            "incidents": {k: release.incident(k) for k, c in calls.items()
                          if c["status"] in ("running", "unknown") and c.get("started")
                          and k in ("verify-0", "confirm-receipt")},
            "reserved_bytes": sum(item["max"] for item in state["objects"].values()),
            "readback_reserved": state["exports"], "retained_bytes": sum(state.get("retained", {}).values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "stage", "status", "inventory", "clean", "authorize-readback"):
        cmd = actions.add_parser(action)
        cmd.add_argument("--digest", required=True)
        if action in ("stage", "check"):
            cmd.add_argument("path")
            cmd.add_argument("--assets", type=Path, required=True)
        if action == "authorize-readback":
            cmd.add_argument("--operation", required=True)
            cmd.add_argument("--reviewed-event", required=True)
        if action == "clean":
            cmd.add_argument("--keep-receipt", action="store_true")
    args = parser.parse_args()
    if args.action in ("stage", "check"):
        manifest, _ = plan(args.path)
        require(manifest["digest"] == args.digest, "Review the changed plan")
        release = Release(manifest)
        files = preflight(manifest, args.assets)
        if args.action == "check":
            return {"source": "Local", "asset_bytes": sum(f[1] for f in files.values()),
                    "jobs": manifest["jobs"], "limit_usd": manifest["cost_usd"]}
    else:
        release = recovery(args.digest)
        if args.action == "status":
            return summary(release)
        if args.action == "authorize-readback":
            release = Release(release.manifest)
            authorize_readback(release, args.operation, args.reviewed_event)
            return summary(release)
    with connection(release) as (client, disk):
        vault = Vault(disk, release)
        with vault.session():
            if args.action == "stage":
                stage(client, vault, files)
            if args.action == "clean":
                vault.clean(args.keep_receipt)
            inventory, pending = vault.inventory()
            return {**summary(release), "files": len(inventory), "bytes": sum(inventory.values()),
                    "pending_uploads": len(pending)}


if __name__ == "__main__":
    try:
        print(json.dumps(main(), sort_keys=True))
    except Exception as error:
        # SDK errors and paths can contain account details. Keep them out of logs.
        print(json.dumps({"error": type(error).__name__, "action": "Check the private reservation and ledger. "
                          "Do not resubmit an uncertain call."}), file=sys.stderr)
        sys.exit(1)
