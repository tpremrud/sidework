"""Stage, check and independently reopen a synthetic project. Default is local."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from importlib.metadata import version
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from uuid import uuid4

from cloud_worker import digest
from rehearse import HERE, SELECTION


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    worker = (HERE / "cloud_worker.py").read_text()
    first = {name: (HERE / "example" / name).read_text() for name in SELECTION}
    if first["snake.py"].count("x > width") != 1:
        raise ValueError("Expected the known right-wall defect")
    second = {**first, "snake.py": first["snake.py"].replace("x > width", "x >= width")}
    files = {"v1": first, "v2": second}
    hashes = {rev: {name: digest(data.encode()) for name, data in inputs.items()}
              for rev, inputs in files.items()}
    run = "sidework-snake-" + uuid4().hex
    calls = []
    trace = {"run": run, "mode": "archil" if args.live else "local",
             "started_utc": datetime.now(timezone.utc).isoformat(), "calls": calls}
    with ExitStack() as stack:
        trace_stream = stack.enter_context(args.trace.open("x")) if args.trace else None
        if args.live:
            import httpx
            from archil import Archil, ExecMountSpec

            class SingleRequest(httpx.AsyncHTTPTransport):
                available = False

                async def handle_async_request(self, req):
                    if not self.available or req.method != "POST" or req.url.path != "/api/exec":
                        raise RuntimeError("Probe refused an additional HTTP request")
                    self.available = False
                    return await super().handle_async_request(req)

            if version("archil") != "0.26.0":
                raise RuntimeError("Use archil 0.26.0 for the bounded probe")
            disk = os.environ["SIDEWORK_ARCHIL_DISK_ID"]
            region = os.environ["ARCHIL_REGION"]
            token = os.getenv("ARCHIL_API_KEY") or (
                Path.home() / ".config/sidework/archil-api-key").read_text().strip()
            transport = SingleRequest(retries=0)
            client = stack.enter_context(Archil(api_key=token, region=region, timeout=55,
                                               max_throttle_wait=0, _http_transport=transport))
            root = Path("/mnt/archil/workspace") / run
            trace.update(region=region, sdk=version("archil"))
        else:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory())) / run

        def invoke(role, payload):
            argv = ["-B", "-c", worker, role, str(root), json.dumps(payload)]
            row = {"role": role, "started_utc": datetime.now(timezone.utc).isoformat()}
            calls.append(row)
            if args.live:
                mount = ExecMountSpec(disk, read_only=True) if role == "read" else ExecMountSpec(disk, conditional=True)
                transport.available = True
                result = client.exec(command=shlex.join(["python3", *argv]),
                                     disks={"workspace": mount}, timeout_seconds=30)
                code, out = result.exit_code, result.stdout
                row["service_total_ms"] = result.timing.total_ms
            else:
                proc = subprocess.run([sys.executable, *argv], capture_output=True, text=True, timeout=30)
                code, out = proc.returncode, proc.stdout
            row.update(exit=code, returned_utc=datetime.now(timezone.utc).isoformat())
            if code:
                raise RuntimeError(f"{role} worker exited {code}")
            row["result"] = json.loads(out)
            return row["result"]

        try:
            if invoke("stage", files) != hashes:
                raise ValueError("Stage returned unexpected checksums")
            receipt = invoke("test", {"inputs": hashes})
            actual = invoke("read", {"inputs": hashes, "receipt": receipt})
            for rev, status, detail in [
                ("v1", 1, "AssertionError: expected a collision, got position (4, 1)"),
                ("v2", 0, "passed"),
            ]:
                expected = {"check": "test_right_wall_collision", "test_exit": status,
                            "detail": detail, "program_sha256": hashes[rev]["snake.py"]}
                if actual.get(rev) != expected:
                    raise ValueError(f"Wrong outcome for {rev}: {actual.get(rev)}")
            trace["verified"] = True
        finally:
            out = json.dumps(trace, indent=2)
            if trace_stream:
                trace_stream.write(out + "\n")
            print(out)


if __name__ == "__main__":
    main()
