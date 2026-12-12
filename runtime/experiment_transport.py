"""The only Archil execution boundary. Never fall back to a non-streamed submission."""
from contextlib import contextmanager
from importlib.metadata import version
import os
from pathlib import Path
import pwd
import re
import shlex

from experiment_catalog import CAP
from experiment_plan import read_at, require
from experiment_release import private, target_digest
from worker import digest

# Independent deadline for the command and all its children, inside the VM deadline.
WATCHDOG = """import os, signal, subprocess, sys
proc = subprocess.Popen(['/bin/sh', '-ec', sys.argv[2]], start_new_session=True, stdin=subprocess.DEVNULL)
try:
    sys.exit(proc.wait(timeout=float(sys.argv[1])))
except subprocess.TimeoutExpired:
    os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()
    sys.exit(124)
"""


class Uncertain(ValueError):
    """The stream did not prove termination. Never resend this job."""


def bounded(command):
    return "exec " + shlex.join(["python3", "-I", "-B", "-c", WATCHDOG, "275", command])


def credential_file():
    path = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".config/sidework/archil-api-key"
    require(path.resolve() == path, "Use the approved job credential file")
    private(path)
    return path


def prerequisites():
    require(version("archil") == "0.26.1", "Use archil 0.26.1 for streamed experiments")
    require(not any(os.environ.get(k) for k in ("ARCHIL_API_KEY", "ARCHIL_S3_BASE_URL", "ARCHIL_GIT_URL",
                                                "ARCHIL_BASE_URL", "ARCHIL_API_URL", "ARCHIL_PROFILE")),
            "Remove Archil overrides from the controller environment")
    return credential_file()


@contextmanager
def connection(release):
    from archil import Archil
    require(target_digest() == release.doc["target"], "Changed Archil destination")
    path = prerequisites()
    key = read_at(None, str(path), 8192).decode().strip()
    require(key and not any(c.isspace() for c in key), "Check the local job credential")
    region = release.doc["region"]
    with Archil(api_key=key, region=region, timeout=310, max_throttle_wait=0) as client:
        disk_id = os.environ["SIDEWORK_ARCHIL_DISK_ID"]
        disk = client.disks.get(disk_id)
        require(disk.id == disk_id and disk.name == release.doc["disk_name"] and disk.status == "available"
                and region in (disk.region, disk.provider + "-" + disk.region), "Approved Disk unavailable")
        yield client, disk


def call(client, disk, release, operation, command, paths, on_start=None):
    """Only the controller supplies commands and mount names. YAML values never enter the shell."""
    from archil import ExecMountSpec, SandboxEgressPolicy, SandboxNetwork
    mounts = {}
    for name, path in paths.items():
        require(re.fullmatch("[a-z][a-z0-9]*", name) and re.fullmatch("[a-zA-Z0-9_-]+(/[a-zA-Z0-9_-]+)*", path),
                "Invalid mount")
        writable = name == "output"
        require(not writable or operation.startswith("producer-"), "Verifier mounts must be read-only")
        subdir = release.doc["prefix"] + "/" + path
        mounts[name] = ExecMountSpec(disk.id, subdirectory=subdir, read_only=not writable, conditional=writable)
    deadline = release.manifest["spec"]["compute"]["timeout_seconds"]
    require(deadline == 285, "Unsupported deadline")
    network = SandboxNetwork(egress=SandboxEgressPolicy(default="deny"))
    script = bounded(command)
    release.export(65536)
    release.intent(operation)
    try:
        process = client.exec(command=script, stream=True, disks=mounts, network=network, timeout_seconds=deadline,
                              vcpu_count=CAP["vcpu"], mem_size_mib=CAP["memory_mib"])
        try:
            release.record(operation, "running", command_sha=digest(script.encode()))
            if on_start:
                on_start()
        finally:
            result = process.wait()
        require(result.status in ("completed", "failed", "cancelled", "timed_out"), "Unknown exit")
    except Exception:
        release.record(operation, "unknown")
        raise Uncertain("Check the previous attempt. No automatic retry.") from None
    if result.status != "completed" or result.exit_code != 0 or len(result.stdout.encode()) > 16384:
        release.record(operation, "failed", exit=result.exit_code, reason=result.status,
                       stderr_sha=digest(result.stderr.encode()))
        raise ValueError("Archil command failed or exceeded its limit")
    output = result.stdout.strip()
    release.record(operation, "completed", exit=0, output=output)
    return output
