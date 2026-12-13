"""Transport only. The caller authorizes a job and validates the returned content.

Trust the installed CLI, OS and local authentication profile. Hashing detects
ordinary updates, not hostile replacement between checks and exec. Neither
read-only mode nor checking emitted events is an OS isolation boundary.
"""
import hashlib
import json
import os
from pathlib import Path
import platform
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time


def _native(path):
    # The npm shim uses /usr/bin/env node and launches a different executable.
    # Bind the actual job to the shipped binary instead of hashing only the shim.
    if path.parts[-4:] != ("@openai", "codex", "bin", "codex.js"):
        return path
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64"}.get(platform.machine())
    triple = {"darwin": "apple-darwin", "linux": "unknown-linux-musl"}.get(sys.platform)
    if not arch or not triple:
        raise ValueError("Unsupported Codex installation")
    package = path.parents[1]
    cpu = "aarch64" if arch == "arm64" else "x86_64"
    vendor = Path("vendor") / f"{cpu}-{triple}" / "bin" / "codex"
    for root in (package / "node_modules", package.parents[1]):
        binary = root / "@openai" / f"codex-{sys.platform}-{arch}" / vendor
        if binary.is_file():
            return binary.resolve(strict=True)
    raise ValueError("Missing native Codex executable")


def locate() -> dict:
    """Resolve the first executable on PATH without executing any code."""
    try:
        found = shutil.which("codex", path=os.environ.get("PATH", ""))
        if found and os.path.isabs(found):
            path = _native(Path(found).resolve(strict=True))
            mode = path.stat().st_mode
            if stat.S_ISREG(mode) and not mode & stat.S_IWOTH and os.access(path, os.X_OK):
                with path.open("rb") as stream:
                    return {"path": str(path), "sha256": hashlib.file_digest(stream, "sha256").hexdigest()}
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError("Codex executable unavailable")


# The default model can advertise subagents even with both agent flags off.
# Keep the tested CLI model explicit. Never fall back to a different model.
MODEL = "gpt-5.6-luna"
_LIMIT = 128 * 1024
_TIMEOUT = 180
_DISABLED = (
    "shell_tool", "unified_exec", "apps", "plugins", "hooks", "multi_agent",
    "multi_agent_v2", "computer_use", "image_generation", "memories",
    "shell_snapshot", "sleep_tool", "view_image", "goals", "browser_use",
    "remote_plugin", "skill_mcp_dependency_install",
)
_FIELDS = ["request", "summary", "source"]
_SCHEMA = {
    "type": "object",
    "properties": {field: {"type": "string"} for field in _FIELDS},
    "required": _FIELDS,
    "additionalProperties": False,
}


def _require(valid):
    if not valid:
        raise ValueError("Invalid Codex transport response")


def context_guard(profile, temp=None, program=None):
    """Allow the CLI to use login, model metadata and local command rules.

    ChatGPT login stays with the installed CLI. SideWork never opens, copies
    or links credentials. Sandbox parameters keep paths out of policy syntax.
    Recheck after status as first use can initialize an empty profile.
    """
    root = Path(profile)
    if not any(root.iterdir()):
        return []
    guard = "/usr/bin/sandbox-exec"
    if sys.platform != "darwin" or not os.access(guard, os.X_OK):
        raise ValueError("Scoped Codex needs macOS. Save locally.")
    if not temp or not program:
        return []
    paths = {
        "PROFILE": root, "JOB": temp, "PROGRAM": program,
        "LOGIN": root / "auth.json", "MODELS": root / "models_cache.json",
        "CACHE": root / "tmp", "INSTALL": root / "installation_id",
        "MIGRATION": root / ".sandbox_migration",
    }
    # A configured CLI loads its local command policies before starting a turn.
    # Grant directory enumeration and exact policy reads, never a subtree grant.
    rules = root / "rules"
    if os.path.lexists(rules):
        if not stat.S_ISDIR(rules.lstat().st_mode):
            raise ValueError("Check the Codex rules directory.")
        paths["RULES"] = rules
        for index, rule in enumerate(sorted(rules.iterdir())):
            if rule.suffix != ".rules":
                continue
            info = rule.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Check the Codex rule files.")
            paths[f"RULE_{index}"] = rule
    prefix = [guard]
    for key, path in paths.items():
        prefix.extend(["-D", key + "=" + str(path)])
    # Keep system libraries, OS services and the CLI transport available.
    policy = """
        (version 1)
        (allow default)
        (deny file-read-data file-write*
            (subpath "/Users") (subpath "/Volumes")
            (subpath "/private/tmp") (subpath "/private/var/folders")
            (subpath (param "PROFILE")))
        (allow file-read-data (literal (param "PROGRAM")) (literal (param "PROFILE"))
            (literal (param "MODELS")) (literal (param "LOGIN")))
        (allow file-read-data file-write* (subpath (param "JOB"))
            (literal (param "INSTALL")) (literal (param "MIGRATION"))
            (subpath (param "CACHE")))
    """
    for key in paths:
        if key.startswith("RULE"):
            policy += f'(allow file-read-data (literal (param "{key}")))\n'
    return [*prefix, "-p", policy]


def _run(identity, args, cwd, env, deadline, prompt=None):
    """Drain one bounded event stream. Never pass input to the status probe."""
    login = prompt is None
    limit = 4096 if login else 2 * 1024 * 1024
    with tempfile.TemporaryFile(dir=cwd.parent) as source:
        if not login:
            source.write(prompt)
            source.seek(0)
        if locate() != identity:
            raise RuntimeError("Codex executable changed")
        if time.monotonic() >= deadline:
            raise TimeoutError
        prefix = [] if login else context_guard(env["CODEX_HOME"], env["TMPDIR"], identity["path"])
        with subprocess.Popen(
            [*prefix, identity["path"], *args], cwd=cwd, env=env, stdin=source,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT if login else subprocess.DEVNULL,
            start_new_session=True,
        ) as proc:
            data = bytearray()
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(proc.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            raise TimeoutError
                        chunk = os.read(proc.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        data.extend(chunk)
                        _require(len(data) <= limit)
                if proc.wait(timeout=max(0, deadline - time.monotonic())):
                    raise RuntimeError("Codex command failed")
                return bytes(data)
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _events(stream, profile_path=None):
    """Accept a single completed turn. An unrecognized item could be a tool."""
    events = [json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
              for line in stream.splitlines()]
    _require(len(events) >= 4 and all(isinstance(e, dict) for e in events))
    # macOS reports our deliberate document denial as a pre-turn diagnostic.
    # No generic warning, tool event, or post-start error is accepted.
    if profile_path and events[1].get("type") == "item.completed":
        item = events[1].get("item")
        expected = (
            f"Failed to read global AGENTS.md instructions from `{profile_path}/AGENTS.md`: "
            "Operation not permitted (os error 1)"
        )
        _require(isinstance(item, dict) and item.get("type") == "error"
                 and item.get("message") == expected)
        del events[1]
    _require(events[0].get("type") == "thread.started"
             and events[1].get("type") == "turn.started"
             and events[-1].get("type") == "turn.completed")
    messages = []
    for event in events[2:-1]:
        item = event.get("item")
        _require(event.get("type") in ("item.started", "item.updated", "item.completed")
                 and isinstance(item, dict) and item.get("type") in ("agent_message", "reasoning"))
        if event["type"] == "item.completed" and item["type"] == "agent_message":
            messages.append(item.get("text"))
    _require(len(messages) == 1 and isinstance(messages[0], str))
    return messages[0].encode("utf-8")


def _read_reply(path, expected):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= _LIMIT)
        raw = file.read(_LIMIT + 1)
    _require(len(raw) <= _LIMIT and raw.strip() and raw.strip() == expected.strip())
    return raw


def login_profile():
    """Pin the chosen directory without opening credentials or inferring an account."""
    path = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("Set up Codex ChatGPT login first.")
    path = path.resolve(strict=True)
    context_guard(path)
    info = path.stat()
    return dict(path=str(path), device=info.st_dev, inode=info.st_ino)


class CodexFailure(RuntimeError):
    """Track where the attempt stopped. Keep the diagnostic outside saved data."""

    def __init__(self, stage, message):
        self.stage = stage
        super().__init__(message)


def call(identity: dict, prompt: bytes, *, profile=None) -> bytes:
    """Run one authorized job, never retrying a failed or uncertain invocation.

    CLI-internal transport behavior and account usage are outside this wrapper.
    The event check detects reported tools after execution, not before use.
    """
    if not isinstance(identity, dict) or not isinstance(prompt, bytes) or not prompt.strip():
        raise ValueError("Missing Codex identity or prompt")
    stage = "profile"
    try:
        profile = profile or login_profile()
        _require(profile == login_profile())
        deadline = time.monotonic() + _TIMEOUT
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            env = {"HOME": str(root), "TMPDIR": str(root), "CODEX_HOME": profile["path"],
                   "PATH": "/usr/bin:/bin", "LC_ALL": "C"}
            status = root / "status"
            status.mkdir(mode=0o700)
            stage = "login"
            login = _run(identity, ["login", "status"], status, env, min(deadline, time.monotonic() + 10))
            if login.strip() != b"Logged in using ChatGPT":
                raise RuntimeError("Codex ChatGPT login required")

            stage = "setup"
            cwd = root / "work"
            cwd.mkdir(mode=0o700)
            schema = root / "schema.json"
            schema.write_text(json.dumps(_SCHEMA), encoding="utf-8")
            reply = root / "last.json"
            _require(not os.path.lexists(reply))
            args = [
                "exec", "--model", MODEL, "--json", "-o", str(reply), "--output-schema", str(schema),
                "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
                "--sandbox", "read-only", "-c", 'model_reasoning_effort="low"',
                "-c", "sqlite_home=" + json.dumps(str(root / "db")),
                "-c", "log_dir=" + json.dumps(str(root / "logs")),
                "-c", "include_environment_context=false", "-c", "project_doc_max_bytes=0",
                "-c", 'web_search="disabled"', "-c", 'forced_login_method="chatgpt"',
            ]
            for name in _DISABLED:
                args.extend(["--disable", name])
            _require(profile == login_profile())
            stage = "command"
            events = _run(identity, [*args, "-"], cwd, env, deadline, prompt)
            stage = "events"
            expected = _events(events, profile["path"])
            stage = "output"
            return _read_reply(reply, expected)
    except (TimeoutError, subprocess.TimeoutExpired):
        raise CodexFailure("timeout", "Codex timed out") from None
    except RecursionError:
        raise CodexFailure(stage, "Codex transport failed") from None
    except RuntimeError as exc:
        raise CodexFailure(stage, str(exc)) from None
    except (ValueError, OSError, subprocess.SubprocessError):
        raise CodexFailure(stage, "Codex transport failed") from None
