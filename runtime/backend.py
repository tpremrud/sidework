"""Run the same bounded worker protocol on a local directory or an Archil disk."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

WORKER = Path(__file__).with_name("worker.py")


class Backend:
    def __init__(self, config, home):
        self.mode = config["backend"]
        self.settings = config
        self.home = home

    def source(self, attempt):
        if self.mode == "local":
            return str(self.home / "objects" / attempt)
        return f"archil://{self.settings['region']}/{self.settings['disk']}/sidework/{attempt}"

    def call(self, role, attempt, payload):
        if self.mode == "local":
            p = subprocess.run([sys.executable, "-B", str(WORKER), role, self.source(attempt)],
                               input=json.dumps(payload), text=True, capture_output=True, timeout=30)
            code, out, err = p.returncode, p.stdout, p.stderr
        else:
            from archil import Archil, ExecMountSpec
            token = os.getenv("ARCHIL_API_KEY") or (Path.home() / ".config/sidework/archil-api-key").read_text().strip()
            writable = role in {"stage", "check"}
            mount = ExecMountSpec(self.settings["disk"], conditional=True) if writable else ExecMountSpec(self.settings["disk"], read_only=True)
            cmd = shlex.join(["python3", "-B", "-c", WORKER.read_text(), role,
                              "/mnt/archil/workspace/sidework/" + attempt, json.dumps(payload)])
            with Archil(api_key=token, region=self.settings["region"], timeout=55, max_throttle_wait=0) as client:
                r = client.exec(command=cmd, disks={"workspace": mount}, timeout_seconds=30)
            code, out, err = r.exit_code, r.stdout, r.stderr
        if code:
            raise ValueError(f"{role} worker exited {code}: {err.strip().splitlines()[-1:]}")
        return json.loads(out)
