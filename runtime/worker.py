"""Worker code shared by local processes and Archil serverless executions."""
import base64
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
from uuid import uuid4

MAX_RESULT = 64 * 1024


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_name(name):
    path = Path(name)
    if not path.parts or path.is_absolute() or path.as_posix() != name or any(part in {".", "..", ".git"} for part in path.parts) or "\x00" in name:
        raise ValueError("Use a selected relative file path: " + repr(name))
    return name


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (".write-" + uuid4().hex)
    with tmp.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def load_inputs(path, expected):
    contents = (path / "manifest.json").read_bytes()
    if digest(contents) != expected:
        raise ValueError("Input manifest changed")
    files = {}
    for name, checksum in json.loads(contents).items():
        data = (path / "files" / safe_name(name)).read_bytes()
        if digest(data) != checksum:
            raise ValueError("Input checksum mismatch: " + name)
        files[name] = data
    return files


def run_check(files, config):
    with tempfile.TemporaryDirectory() as temporary:
        workspace = Path(temporary).resolve() / "project"
        for name, data in files.items():
            target = workspace / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        output = workspace / safe_name(config["output"]) if config["output"] else None
        if output is not None and output.exists():
            raise ValueError("The declared output must be separate from every selected input")
        script = safe_name(config["check"])
        runner = sys.executable if script.endswith(".py") else "/bin/bash"
        cmd = [runner, str(workspace / script), *config["args"]]
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            process = subprocess.Popen(cmd, cwd=workspace, stdout=stdout, stderr=stderr,
                                       env={"PATH": os.defpath, "HOME": temporary, "PYTHONDONTWRITEBYTECODE": "1"},
                                       start_new_session=True)
            try:
                exit_code = process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise ValueError("Check exceeded the 15-second limit")
            stdout.seek(0)
            stderr.seek(0)
            if exit_code:
                detail = stderr.read(MAX_RESULT).decode(errors="replace").strip()
                raise ValueError(f"Check exited {exit_code}: {detail[-1000:]}")
            if output is not None:
                if output.resolve() != output or not output.is_file():
                    raise ValueError("Expected the declared output file")
                with output.open("rb") as stream:
                    result = stream.read(MAX_RESULT + 1)
            else:
                result = stdout.read(MAX_RESULT + 1)
        if len(result) > MAX_RESULT:
            raise ValueError("Result exceeds 64 KiB")
        if not result.decode("utf-8").strip():
            raise ValueError("expected a text result")
        return result


def perform(role, directory, payload):
    if role == "stage":
        directory.mkdir(parents=True, exist_ok=False)
        manifest = {}
        for name, value in payload["files"].items():
            data = base64.b64decode(value, validate=True)
            atomic(directory / "files" / safe_name(name), data)
            manifest[name] = digest(data)
        atomic(directory / "manifest.json", encoded(manifest))
        return {"snapshot": digest(encoded(manifest))}
    files = load_inputs(directory, payload["snapshot"])
    if role == "verify":
        return {"files": sorted(files), "snapshot": payload["snapshot"]}
    if role == "check":
        try:
            data = run_check(files, payload["config"])
        except (ValueError, OSError) as error:
            return {"failure": str(error)}
        atomic(directory / "result.txt", data)
        receipt = {"sha256": digest(data), "size": len(data), "snapshot": payload["snapshot"]}
        atomic(directory / "completed.json", encoded(receipt))
        return receipt
    if role == "read":
        receipt = json.loads((directory / "completed.json").read_bytes())
        if receipt != payload["receipt"]:
            raise ValueError("Result manifest changed")
        data = (directory / "result.txt").read_bytes()
        if digest(data) != receipt["sha256"] or len(data) != receipt["size"]:
            raise ValueError("Result artifact changed")
        return {"text": data.decode(), "sha256": digest(data)}
    raise ValueError("Unsupported operation")


if __name__ == "__main__":
    request = sys.argv[3] if len(sys.argv) > 3 else sys.stdin.read()
    print(json.dumps(perform(sys.argv[1], Path(sys.argv[2]), json.loads(request))))
