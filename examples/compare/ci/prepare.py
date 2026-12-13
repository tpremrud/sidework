"""Turn a private list of relative filenames into a new local comparison."""
import argparse
import json
from pathlib import Path
import re
import shutil

HERE = Path(__file__).resolve().parent


def category(name):
    # Use directory components and string comparisons independently of the glob.
    _, group, *_ = name.split("/")
    if group == "regrtestdata" or not name.split("/")[-1].startswith("test_"):
        return "skip"
    return "probe" if group == "leakers" else "regular"


def prepare(source, dest):
    names = source.read_text(encoding="utf-8").splitlines()
    if not names or len(names) != len(set(names)):
        raise ValueError("Expected a nonempty list of unique paths")
    cases, labels = [], {}
    for name in names:
        if (len(name) > 96 or not re.fullmatch(r"test/(?:[\w.-]+/)*[\w.-]+\.py", name, re.ASCII)
                or {".", ".."}.intersection(name.split("/"))):
            raise ValueError("Expected relative test/ Python paths up to 96 ASCII characters")
        key = name.replace("/", ":")
        cases.append({"id": key, "title": name})
        labels[key] = category(name)

    dest.mkdir(mode=0o700)
    for file in ("comparison.json", "legacy.py", "direct.py", "swapped.py", "grade.py", "revised.py"):
        shutil.copyfile(HERE / file, dest / file)
    for file, data in (("cases.json", {"cases": cases, "context": {}}), ("labels.json", labels)):
        (dest / file).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path, help="New directory outside the checkout")
    args = parser.parse_args()
    prepare(args.source, args.dest)
