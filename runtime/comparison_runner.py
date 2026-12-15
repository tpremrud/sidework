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
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time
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
        # Python's decoder accepts escaped unpaired surrogates.
        if b"\\ud" in raw or b"\\uD" in raw:
            json.dumps(obj, ensure_ascii=False).encode("utf-8")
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
        path = Path(path).absolute()
        _require(path.name == "comparison.json", "Expected comparison.json")
        # macOS exposes its system temporary directories through these two links.
        aliases = {Path("/var"), Path("/tmp")} if sys.platform == "darwin" else set()
        for parent in path.parents:
            _require(parent in aliases or not parent.is_symlink(), "Linked project directory")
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
    inputs = [config["cases"], config["references"]]
    scripts = [config["grader"]] + [c["file"] for c in candidates]
    for name in inputs + scripts:
        is_data = name in inputs
        suffix = (".json", ".json.gz") if is_data else ".py"
        _require(_matches(_FILE, name) and name.casefold() not in used and name.endswith(suffix),
                 "Invalid or duplicate filename")
        used.add(name.casefold())
        files[name] = _read(path.parent / name, _DATA if is_data else _CODE)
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
    try:
        keys = iter(ids)
    except TypeError:
        raise ValueError("Invalid case selection") from None
    doc = _case_data(raw)
    wanted = set()
    for key in keys:
        _require(_matches(_ID, key) and key not in wanted, "Invalid case selection")
        wanted.add(key)
    doc["cases"] = [row for row in doc["cases"] if row["id"] in wanted]
    _require(wanted and len(doc["cases"]) == len(wanted), "Unknown or empty case selection")
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()


_TIMEOUT = 180


def _capture(process):
    deadline = time.monotonic() + _TIMEOUT
    result = bytearray()
    with selectors.DefaultSelector() as events:
        events.register(process.stdout, selectors.EVENT_READ)
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not events.select(left):
                raise RuntimeError("Comparison script timed out")
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                break
            if len(result) + len(chunk) > _OUTPUT:
                raise RuntimeError("Comparison output too large")
            result.extend(chunk)
    if process.wait(timeout=max(0, deadline - time.monotonic())):
        raise RuntimeError("Comparison script failed")
    return bytes(result)


def _run(script, code, files, *args, lease=None):
    _require(isinstance(code, bytes) and 0 < len(code) <= _CODE, "Invalid script size")
    try:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / script).write_bytes(code)
            for name, data in files.items():
                (root / name).write_bytes(data)
            with subprocess.Popen(
                [sys.executable, "-IB", script, *files, *args], cwd=root,
                env={"HOME": folder, "TMPDIR": folder, "LC_ALL": "C"},
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                # An interrupted controller cannot allow a retry while this child is still running.
                start_new_session=True, pass_fds=(lease,) if lease is not None else (),
            ) as process:
                try:
                    return _capture(process)
                finally:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
    except subprocess.TimeoutExpired:
        raise RuntimeError("Comparison script timed out") from None
    except OSError:
        raise RuntimeError("Cannot run comparison script") from None


def _ids(inputs):
    return {row["id"] for row in _case_data(inputs)["cases"]}


def _check_output(output, ids):
    _require(_object(output, _OUTPUT).keys() == ids, "Output must cover exactly the input cases")


def execute(code: bytes, inputs: bytes, *, lease=None) -> bytes:
    """Run a candidate with just the public cases and return its exact stdout."""
    ids = _ids(inputs)
    output = _run("candidate.py", code, {"cases.json": inputs}, lease=lease)
    _check_output(output, ids)
    return output


def _safe_fields(value):
    if isinstance(value, str):
        return len(value) <= 1024 and value.isprintable()
    if isinstance(value, dict):
        return all(_text(k) and _safe_fields(v) for k, v in value.items())
    if isinstance(value, list):
        return all(_safe_fields(v) for v in value)
    return True


def grade(code: bytes, inputs: bytes, labels: bytes, output: bytes, rule: str) -> dict:
    """Check a saved output independently, including for a filtered case set."""
    _require(_matches(_SLUG, rule), "Invalid rule")
    ids = _ids(inputs)
    _require(ids.issubset(_object(labels, _DATA)), "Missing reference")
    _check_output(output, ids)
    files = {"cases.json": inputs, "labels.json": labels, "output.json": output}
    result = _object(_run("grade.py", code, files, rule), _OUTPUT)
    _require(set(result) == {"metrics", "rows"}, "Invalid grade")
    metrics = result["metrics"]
    _require(isinstance(metrics, dict) and metrics and all(
        _text(k) and type(v) in (int, float) and abs(v) <= sys.float_info.max
        for k, v in metrics.items()), "Invalid metrics")
    rows = result["rows"]
    _require(isinstance(rows, list) and len(rows) == len(ids), "Wrong number of grades")
    for row in rows:
        _require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] in ids
                 and type(row.get("ok")) is bool
                 and all(isinstance(row.get(k), str) for k in ("expected", "actual", "detail")),
                 "Invalid or duplicate grade row")
        try:
            _require(_safe_fields(row), "Unsafe grade text")
        except RecursionError:
            raise ValueError("Grade nested too deeply") from None
        ids.remove(row["id"])
    return result
