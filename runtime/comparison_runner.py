"""Local comparison primitives for trusted, reviewed Python scripts.

Temporary directories and isolated Python keep the supplied files and environment
small. This is not a sandbox. Scripts retain the operator's OS permissions.
"""
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import zlib

_DATA = 256 << 20
_CODE = 2 << 20
_OUTPUT = 32 << 20
_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,96}")
_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _pairs(pairs):
    obj = {}
    for key, value in pairs:
        _require(key not in obj, "Duplicate JSON key")
        obj[key] = value
    return obj


def _number(raw):
    value = float(raw)
    _require(math.isfinite(value), "Nonfinite number")
    return value


def _object(raw, limit):
    _require(isinstance(raw, bytes) and len(raw) <= limit, "Invalid JSON size")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
                         parse_float=_number, parse_constant=_number)
    except (ValueError, RecursionError):
        raise ValueError("Invalid or ambiguous JSON") from None
    _require(isinstance(obj, dict), "Expected a JSON object")
    return obj


def _text(value, limit=160):
    return (isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()
            and bool(value.strip()))


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value)


def _case_data(raw):
    doc = _object(raw, _DATA)
    rows = doc.get("cases")
    _require(isinstance(rows, list) and rows and isinstance(doc.get("context", {}), dict),
             "Invalid case document")
    seen = set()
    for row in rows:
        _require(isinstance(row, dict) and _matches(_ID, row.get("id"))
                 and row["id"] not in seen and _text(row.get("title"), 256),
                 "Invalid or duplicate case")
        seen.add(row["id"])
    return doc


def _read(path, limit):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            _require(stat.S_ISREG(os.fstat(fd).st_mode), "Expected regular file")
            if path.name.endswith(".gz"):
                with gzip.GzipFile(fileobj=source) as stream:
                    data = stream.read(limit + 1)
            else:
                data = source.read(limit + 1)
    except (OSError, EOFError, zlib.error, ValueError):
        raise ValueError("Cannot read comparison file") from None
    _require(0 < len(data) <= limit, "Invalid comparison file size")
    return data


def load_recipe(path) -> dict:
    """Snapshot only the named files, hashing uncompressed content."""
    try:
        path = Path(path)
        _require(path.name == "comparison.json" and not path.parent.is_symlink(),
                 "Expected comparison.json in a project directory")
    except (TypeError, OSError):
        raise ValueError("Invalid comparison path") from None
    config = _object(_read(path, 64 << 10), 64 << 10)
    _require(set(config) == {"schema", "name", "rules", "cases", "references", "grader", "candidates"}
             and type(config["schema"]) is int and config["schema"] == 1 and _text(config["name"]),
             "Invalid comparison manifest")
    rules = config["rules"]
    _require(isinstance(rules, list) and rules and all(_matches(_SLUG, r) for r in rules)
             and len(set(rules)) == len(rules), "Invalid or duplicate rules")
    candidates = config["candidates"]
    _require(isinstance(candidates, list) and 2 <= len(candidates) <= 6,
             "Expected two to six implementations")
    identities = set()
    for c in candidates:
        _require(isinstance(c, dict) and set(c) == {"id", "name", "file"}
                 and _matches(_SLUG, c["id"]) and c["id"] not in identities and _text(c["name"]),
                 "Invalid or duplicate implementation")
        identities.add(c["id"])

    files = {}
    used = {"comparison.json"}
    for name, code in [(config["cases"], False), (config["references"], False),
                       (config["grader"], True), *((c["file"], True) for c in candidates)]:
        _require(_matches(_FILE, name) and name.casefold() not in used
                 and name.endswith(".py" if code else (".json", ".json.gz")),
                 "Invalid or duplicate filename")
        used.add(name.casefold())
        files[name] = _read(path.parent / name, _CODE if code else _DATA)
    cases = _case_data(files[config["cases"]])["cases"]
    labels = _object(files[config["references"]], _DATA)
    _require(all(row["id"] in labels for row in cases), "Missing reference")
    hashes = {key: hashlib.sha256(value).hexdigest() for key, value in files.items()}
    bound = json.dumps([config, hashes], sort_keys=True, separators=(",", ":")).encode()
    return dict(config=config, files=files, cases=cases, hashes=hashes,
                digest=hashlib.sha256(bound).hexdigest())


def case_bytes(recipe, ids=None) -> bytes:
    """Return the original inputs or a subset in their original order."""
    raw = recipe["files"][recipe["config"]["cases"]]
    if ids is None:
        return raw
    doc = _case_data(raw)
    wanted = set()
    for key in ids:
        _require(_matches(_ID, key) and key not in wanted, "Invalid case selection")
        wanted.add(key)
    doc["cases"] = [row for row in doc["cases"] if row["id"] in wanted]
    _require(wanted and len(doc["cases"]) == len(wanted), "Unknown or empty case selection")
    return json.dumps(doc, separators=(",", ":")).encode()
