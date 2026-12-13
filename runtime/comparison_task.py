"""Run one reviewed implementation or audit saved outputs on controller-supplied mounts."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import time

import comparison_runner as runner


def _require(condition):
    if not condition:
        raise ValueError("Invalid comparison task or mounted content")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode()


def _validate(spec):
    _require(type(spec) is dict)
    if spec.get("action") == "run":
        _require(spec.keys() == {"action", "input", "code", "ids"})
        ids = spec["ids"]
        _require(type(ids) is list and len(ids) in (0, 2))
        _require(all(isinstance(i, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}", i)
                     for i in ids) and len(set(ids)) == len(ids))
        hashes = [spec["input"], spec["code"]]
    else:
        _require(spec.get("action") == "verify" and
                 spec.keys() == {"action", "input", "labels", "grader", "rule", "outputs"})
        rule, outputs = spec["rule"], spec["outputs"]
        _require(isinstance(rule, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", rule))
        _require(type(outputs) is dict and 1 <= len(outputs) <= 6)
        _require(all(isinstance(k, str) and re.fullmatch("r[0-5]", k) for k in outputs))
        hashes = [spec["input"], spec["labels"], spec["grader"], *outputs.values()]
    _require(all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in hashes))


def _mounts(root, spec):
    # Isolated Python does not hide absolute paths. Never co-mount audit data with a candidate.
    expected = {"input": {"cases.json.gz"}}
    if spec["action"] == "run":
        expected.update(code={"candidate.py"}, output=set())
    else:
        expected["audit"] = {"grade.py", "labels.json.gz"}
        expected.update({key: {"result.json"} for key in spec["outputs"]})
    if (root / "tool").exists():
        expected["tool"] = {"comparison_task.py", "comparison_runner.py"}
    _require(not root.is_symlink() and {p.name for p in root.iterdir()} == expected.keys())
    for name, entries in expected.items():
        folder = root / name
        _require(not folder.is_symlink() and folder.is_dir())
        mounted = {p.name for p in folder.iterdir()}
        if (name == "output" or name in spec.get("outputs", {})) and "ready" in mounted:
            # The operator creates output prefixes using this exact five-byte marker.
            _require(runner._read(folder / "ready", 5) == b"ready")
            mounted.remove("ready")
        _require(mounted == entries)


def _read(path, limit, digest):
    # Match the runner's bounded gzip expansion and regular-file checks.
    raw = runner._read(path, limit)
    _require(_sha(raw) == digest)
    return raw


def perform(root: Path, spec: dict) -> dict:
    _validate(spec)
    _mounts(root, spec)
    boot = Path("/proc/sys/kernel/random/boot_id").read_bytes() if sys.platform == "linux" else b"offline"
    receipt = {"boot": _sha(boot)}
    inputs = _read(root / "input/cases.json.gz", runner._DATA, spec["input"])
    if spec["action"] == "run":
        code = _read(root / "code/candidate.py", runner._CODE, spec["code"])
        if spec["ids"]:
            recipe = {"config": {"cases": "cases.json"}, "files": {"cases.json": inputs}}
            inputs = runner.case_bytes(recipe, spec["ids"])
        start = time.time_ns()
        raw = runner.execute(code, inputs)
        end = time.time_ns()
        _require(end >= start)
        with (root / "output/result.json").open("xb") as stream:
            _require(stream.write(raw) == len(raw))
            stream.flush()
            os.fsync(stream.fileno())
        return dict(receipt, started_ns=start, ended_ns=end, sha256=_sha(raw), size=len(raw))

    grader = _read(root / "audit/grade.py", runner._CODE, spec["grader"])
    labels = _read(root / "audit/labels.json.gz", runner._DATA, spec["labels"])
    grades = {}
    for key, digest in spec["outputs"].items():
        raw = _read(root / key / "result.json", runner._OUTPUT, digest)
        if not grades:
            start = time.time_ns()
        grade = runner.grade(grader, inputs, labels, raw, spec["rule"])
        end = time.time_ns()
        grades[key] = _sha(_json(grade))
    _require(end >= start)
    return dict(receipt, started_ns=start, ended_ns=end, grades=grades)


# Load the exact verified bytes, without adding a mounted directory to sys.path.
_TOOLS = ("comparison_runner", "comparison_task")
_BOOTSTRAP = """
import base64, hashlib, json, os, stat, sys, types
from pathlib import Path
try:
    root = Path(sys.argv[-1])
    tool = root / 'tool'
    if tool.is_symlink():
        raise ValueError
    sources = {}
    for name, digest in zip(('comparison_runner', 'comparison_task'), sys.argv[1:3]):
        fd = os.open(tool / (name + '.py'), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError
            raw = stream.read(1048577)
        if len(raw) > 1048576 or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError
        sources[name] = raw
    for name, raw in sources.items():
        module = sys.modules[name] = types.ModuleType(name)
        exec(compile(raw, name, 'exec'), module.__dict__)
    receipt = module.perform(root, json.loads(base64.b64decode(sys.argv[3])))
    reply = module._json(receipt)
    if len(reply) > 16384:
        raise ValueError
    sys.stdout.buffer.write(reply)
except Exception:
    sys.exit(1)
"""


def command(spec: dict) -> str:
    _validate(spec)
    hashes = [_sha(runner._read(Path(__file__).with_name(name + ".py"), 1 << 20))
              for name in _TOOLS]
    payload = base64.b64encode(_json(spec)).decode("ascii")
    return "exec " + shlex.join(["python3", "-IB", "-c", _BOOTSTRAP, *hashes, payload, "/mnt/archil"])
