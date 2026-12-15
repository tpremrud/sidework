"""Load a recorded search comparison through the ordinary local CLI. No account required."""
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[1] / "runtime" / "search_checks.py"
RUN = "7276737c9c58049ee5e69e101a2c4ce0db91766c0101907a3f219da954361fc7"
PINS = (
    "8bbe93abfac33fe3bb7397cf2de780b8a91b1638352a768929dd2e588997a3d9",
    "26859d8735e065b1edf7b0eb53a626d2d413ace6ab8ffcb4099cf9afb511cc6f",
)
REPLIES = ("rollback", "brand")
FILES = {
    "targets.jsonl": "4b9bf164572af966b1608e8db5679e3bbf7bec47bb902ccff6ba9bcd4f4f3ba5",
    "rollback.json": "2c20129a7ed08bc2c0ec35087f6d4987e29f7f98c9b36539621289e9d60e90fc",
    "brand.json": "177a411d3e8fc2f09a7c769eb0e272263a52f58d534889e87a368bb0732e70c6",
}


def request(library, *args, restoring_both=False):
    completed = subprocess.run(
        [sys.executable, "-IB", CLI, *args], env={"SIDEWORK_DATA_DIR": library},
        capture_output=True, text=True, timeout=10,
    )
    if completed.returncode:
        error = json.loads(completed.stdout or "{}").get("error", "")
        if restoring_both and error == "Candidate restored. Check the other version with its original reply.":
            return None
        if error == "A saved candidate is incomplete. Check the original reply again.":
            raise SystemExit("A saved reply is incomplete. With both original pins, run "
                             "python3 -IB examples/release-review/replay.py --restore-missing")
        raise SystemExit("Cannot verify this replay. Check the installed reader and saved files in your library.")
    return json.loads(completed.stdout)


def restore(library, work):
    # Only the normal check command writes. Require the exact original set and both reply pins.
    record = Path(library).resolve() / "search-checks" / RUN
    if record.resolve() != record:
        raise SystemExit("Restore requires the original local folder.")
    missing = []
    for version, digest in enumerate(PINS, 1):
        pin = record / f"candidate-{version}.pin"
        body = pin.with_suffix(".json")
        if (pin.is_symlink() or not pin.is_file() or pin.stat().st_size != 65
                or pin.read_bytes() != (digest + "\n").encode()):
            raise SystemExit("Restore requires both original pins. Keep the current files for review.")
        if not os.path.lexists(body):
            missing.append(version)
        elif (body.is_symlink() or not body.is_file() or body.stat().st_size > 65536
              or sha256(body.read_bytes()).hexdigest() != digest):
            raise SystemExit("A saved reply differs. Nothing was replaced.")
    if not missing:
        raise SystemExit("No missing replies. Run the example without --restore-missing.")
    for version in missing:
        request(library, "check", RUN, work / (REPLIES[version-1] + ".json"), "--version", str(version),
                restoring_both=(missing == [1, 2] and version == 1))


def main(restore_missing=False):
    library = os.environ.get("SIDEWORK_DATA_DIR", "")
    if not Path(library).is_absolute():
        raise SystemExit("Set SIDEWORK_DATA_DIR to the same absolute folder you use for the desktop.")
    with TemporaryDirectory() as work:
        replay(library, Path(work), restore_missing)


def replay(library, work, restore_missing=False):
    for name, expected in FILES.items():
        path = HERE / name
        data = path.read_bytes() if path.is_file() and not path.is_symlink() else b""
        if sha256(data).hexdigest() != expected:
            raise SystemExit("Recording unavailable. Restore the original example files first.")
        (work / name).write_bytes(data)

    if restore_missing:
        restore(library, work)
    run = request(library, "import", work / "targets.jsonl", "--name", "Catalog replay")["run_id"]
    reports = []
    for version, name in enumerate(REPLIES, 1):
        saved = request(library, "check", run, work / (name + ".json"), "--version", str(version))
        grades = []
        for rule in ("target", "accepted"):
            view = request(library, "show", run, "--candidate", saved["candidate_id"], "--rule", rule)
            grade = view["candidate"]
            if (grade["candidate_id"] != saved["candidate_id"] or grade["rule"] != rule
                    or grade["coverage"] != "complete" or grade["total"] != 100):
                raise SystemExit("Incomplete recording. Check the original files.")
            grades.append(f'{grade["matched"]}/{grade["total"]}')
        label = ("Title only", "Title + brand")[version-1]
        reports.append(f"V{version}  {label:<15}  {grades[0]} target IDs    {grades[1]} accepted IDs")

    print("Catalog replay · 100 selected queries · saved answers · 0 model calls")
    print(*reports, sep="\n")
    print("Run", run)
    print("Open Projects → My search checks → Catalog replay.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--restore-missing", action="store_true",
                        help="Recover missing saved replies only when both original pins are intact.")
    try:
        main(parser.parse_args().restore_missing)
    except (KeyError, ValueError, OSError, subprocess.TimeoutExpired):
        raise SystemExit("Could not finish this replay. Check the local reader and library.") from None
