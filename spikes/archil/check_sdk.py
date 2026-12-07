"""Check real SDK serialization against a local HTTP test double, without credentials."""

import json
from pathlib import Path
import shlex
import subprocess
import tempfile

import httpx
from archil import Archil
from handoff import SDK_VERSION, handoff, live_runner, version


def check(root):
    seen = []
    attempt = Path("/mnt/archil/workspace/sidework-d0-offline")

    def transport(request):
        assert request.method == "POST" and request.url.path == "/api/exec"
        body = json.loads(request.content)
        argv = shlex.split(body["command"])
        role = argv[3]
        assert len(seen) < 2 and role == ("produce", "consume")[len(seen)]
        assert argv[:2] == ["python3", "-c"] and argv[4] == str(attempt)
        assert body["disks"] == {"workspace": {"disk": "dsk-offline", "conditional": role == "produce", "readOnly": role == "consume"}}
        argv[4] = str(root / attempt.name)
        result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        seen.append(role)
        return httpx.Response(200, json={"success": True, "data": {
            "exitCode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
            "timing": {"totalMs": 0, "queueMs": 0, "executeMs": 0},
        }})

    with Archil(api_key="offline-test", region="aws-us-east-1", _http_transport=httpx.MockTransport(transport)) as client:
        observations = []
        result = handoff(live_runner(client, "dsk-offline", observations), attempt, '{"values":[17,10,15]}')
    assert seen == ["produce", "consume"]
    assert [row["role"] for row in observations] == seen
    print(f"Offline SDK {SDK_VERSION}: {len(seen)} POST /api/exec requests; writer conditional, reader read-only; local sum {result['sum']}")


if __name__ == "__main__":
    if version("archil") != SDK_VERSION:
        raise SystemExit(f"Use archil=={SDK_VERSION}")
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
