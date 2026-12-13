"""Skip harness fixtures at every depth while keeping leak probes."""
import json
from pathlib import PurePosixPath
import sys


def select(name):
    path = PurePosixPath(name)
    return path.match("test_*.py") and not path.is_relative_to("test/regrtestdata")


with open(sys.argv[1], encoding="utf-8") as source:
    print(json.dumps({row["id"]: select(row["title"]) for row in json.load(source)["cases"]}))
