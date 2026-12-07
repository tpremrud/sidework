"""Compare a team's required Python minors against two saved Django observations."""

import argparse
import hashlib
import json
from pathlib import Path
import re


def python_minor(value):
    if not re.fullmatch(r"[0-9]+\.[0-9]+", value):
        raise argparse.ArgumentTypeError("use a Python minor version such as 3.12")
    return value


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("python_minors", nargs="+", type=python_minor, help="each Python minor the team must support")
parser.add_argument("--evidence", type=Path, default=Path(__file__).with_name("observations.json"),
                    help="path to the saved compatibility observations")
args = parser.parse_args()
evidence = args.evidence.read_bytes()
releases = json.loads(evidence)["releases"]
required = set(args.python_minors)
results = []
for release in releases:
    missing = sorted(required.difference(release["documented_python_minors"]))
    results.append({
        "django": release["django"],
        "eligible": not missing,
        "missing_from_source": missing,
        "source": release["source"],
    })
print(json.dumps({
    "evidence_sha256": hashlib.sha256(evidence).hexdigest(),
    "required_python_minors": args.python_minors,
    "results": results,
}, indent=2))
