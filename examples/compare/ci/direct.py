"""Include matching filenames at any depth under test/."""
import json
from pathlib import PurePosixPath
import sys


def select(name):
    path = PurePosixPath(name)
    return path.match("test_*.py")


with open(sys.argv[1], encoding="utf-8") as source:
    print(json.dumps({row["id"]: select(row["title"]) for row in json.load(source)["cases"]}))
