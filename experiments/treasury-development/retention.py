"""Retire exactly the three temporary weight/runtime objects after trial verification."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from preflight import snapshot
from provider import FILES, PREFIX, WEIGHTS, client, existing_disk, save


def retire(assets, evidence, receipt):
    if receipt.exists():
        raise FileExistsError(receipt)
    with client() as c:
        disk = existing_disk(c)
        keys = {f"{WEIGHTS}/{name}": (assets / name).stat().st_size for name in FILES}
        inventory = disk.list_objects(WEIGHTS + "/", recursive=True)
        if {o.key: o.size for o in inventory.objects} != keys:
            raise ValueError("Temporary object set or sizes changed")
        smoke = json.loads((evidence / "runtime-smoke.json").read_bytes())
        if smoke.get("exit") != 0 or not all(
            name + ": OK" in smoke["stdout"] for name in FILES
        ):
            raise ValueError("Missing cloud checksum receipt")
        before = snapshot()
        for key in sorted(keys):
            disk.delete_object(key)
        if any(disk.head_object(key) is not None for key in keys):
            raise ValueError("Temporary removal incomplete")
        retained = disk.list_objects(PREFIX + "/", recursive=True).objects
    save(
        receipt,
        {
            "utc": datetime.now(timezone.utc).isoformat(),
            "removed_bytes": sum(keys.values()),
            "removed": keys,
            "retained_object_count": len(retained),
            "retained_bytes": sum(o.size for o in retained),
            "pre_cleanup_meter": before,
            "post_cleanup_meter": snapshot(),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("assets", "evidence", "receipt"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    retire(args.assets, args.evidence, args.receipt)
