"""Rehearse locally, or run five bounded executions on one disposable Archil disk."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4
from contextlib import redirect_stdout


FILES = ("observations.json", "compare.py")
POLICIES = [["3.11", "3.12"], ["3.12"]]
GOLD = [["5.2.8"], ["5.2.8", "6.0"]]
EXA_URL = "https://mcp.exa.ai/mcp"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def instant():
    return datetime.now(timezone.utc).isoformat()


def parse_sources(text):
    frames = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    messages = [json.loads(frame) for frame in frames] if frames else [json.loads(text)]
    response = next(msg for msg in messages if msg.get("id") == 3)
    if "error" in response or response["result"].get("isError"):
        raise ValueError("Exa returned a tool error")
    sources = {}
    for block in response["result"]["content"]:
        if block.get("type") != "text":
            continue
        title = None
        for line in block["text"].splitlines():
            field = re.match(r"^\s*(?:[-#*\s]+)?(Title|URL)\s*:\s*\**\s*(.*?)\s*$", line, re.I)
            if not field:
                continue
            label, value = field.groups()
            if label.lower() == "title":
                title = value.strip("* ").strip()[:200]
            elif title:
                url = value.strip("<> ")
                if urlsplit(url).scheme == "https" and urlsplit(url).hostname:
                    sources[url] = {"title": title, "url": url}
                title = None
    if not sources:
        raise ValueError("no title and HTTPS source URL pairs in Exa response")
    return list(sources.values())[:3]


def discover(offline):
    if offline:
        sample = "Title: Offline fixture\nURL: https://example.org/sky\n"
        raw = "data: " + json.dumps({"id": 3, "result": {"content": [{"type": "text", "text": sample}]}})
    else:
        query = {"query": "New night sky observing highlights in December 2026 from astronomy outreach publishers",
                 "objective": "Find a public December skywatching guide with its title and URL for an amateur astronomy reader.",
                 "numResults": 3}
        body = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "web_search_exa", "arguments": query}}
        request = Request(EXA_URL, data=json.dumps(body).encode(), headers={
            "User-Agent": "SideWork-D0/1.0", "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"})
        with urlopen(request, timeout=12) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError("Exa response exceeded 256 KiB")
        raw = raw.decode()
    return parse_sources(raw)


def replay(folder, pinned):
    for name in FILES:
        if digest((folder / name).read_bytes()) != pinned[name]:
            raise ValueError("pinned file digest mismatch")
    attempts = []
    def forbid_remote(event, args):
        if event in {"socket.connect", "subprocess.Popen", "os.system"}:
            attempts.append(event)
            raise RuntimeError("unexpected network or shell call during replay")
    sys.addaudithook(forbid_remote)
    winners = []
    for policy in POLICIES:
        sys.argv = [str(folder / "compare.py"), "--evidence", str(folder / "observations.json"), *policy]
        output = io.StringIO()
        with redirect_stdout(output):
            runpy.run_path(sys.argv[0], run_name="__main__")
        result = json.loads(output.getvalue())
        if result["evidence_sha256"] != pinned["observations.json"] or result["required_python_minors"] != policy:
            raise ValueError("replay used unexpected evidence or arguments")
        winners.append([r["django"] for r in result["results"] if r["eligible"]])
    return {"eligible": winners, "policies": POLICIES, "pinned": pinned, "network_or_shell_attempts": attempts}


def worker(role, base, mode, *args):
    project, explore, partial = [Path(base + "-" + suffix) for suffix in ("project", "explore", "partial")]
    if role == "project":
        project.mkdir()
        files = json.loads(args[0])
        for name in FILES:
            save(project / name, files[name].encode())
        return {"pinned": {name: digest((project/name).read_bytes()) for name in FILES}}
    if role == "explore":
        explore.mkdir()
        try:
            observed = {"status": "ready", "sources": discover(mode == "local")}
        except Exception as error:
            observed = {"status": "blocked", "error": f"{type(error).__name__}: {str(error)[:200]}"}
        save(explore / "result.json", json.dumps(observed).encode())
        return observed
    if role == "replay":
        return replay(project, json.loads(args[0]))
    if role == "interrupt":
        partial.mkdir()
        save(partial / "records", b"unfinished")
        sys.exit(41)
    if role == "verify":
        if (partial / "records").read_bytes() != b"unfinished" or (partial / "manifest.json").exists():
            raise ValueError("failure injection did not leave the expected incomplete state")
        return {"incomplete": "withheld", "explore": json.loads((explore / "result.json").read_bytes()),
                "pinned": {name: digest((project/name).read_bytes()) for name in FILES}}
    raise ValueError(role)


def exercise(mode, root):
    driver = Path(__file__).resolve()
    sample = driver.parent.parent / "project-example"
    files = {name: (sample / name).read_bytes().decode() for name in FILES}
    pinned = {name: digest(content.encode()) for name, content in files.items()}
    run = "sidework-d0-" + uuid4().hex
    base = str(root / run)
    def invoke(role, *args):
        row = {"role": role, "started": instant()}
        try:
            if mode == "local":
                proc = subprocess.run([sys.executable, str(driver), "worker", role, base, mode, *args],
                                      capture_output=True, text=True, timeout=35)
                code, out, err = proc.returncode, proc.stdout, proc.stderr
            else:
                from archil import Archil, ExecMountSpec
                readonly = role in {"replay", "verify"}
                mount = ExecMountSpec(os.environ["SIDEWORK_ARCHIL_DISK_ID"], read_only=readonly, conditional=not readonly)
                cmd = shlex.join(["python3", "-c", driver.read_text(), "worker", role, base, mode, *args])
                with Archil(region=os.environ["ARCHIL_REGION"], timeout=45, max_throttle_wait=0) as client:
                    result = client.exec(command=cmd, disks={"workspace": mount})
                code, out, err = result.exit_code, result.stdout, result.stderr
                row["service_ms"] = vars(result.timing)
            row["exit"] = code
            if out.strip():
                row["output"] = json.loads(out)
            if err.strip():
                row["stderr"] = err.strip()[-400:]
        except Exception as err:
            row["unknown"] = type(err).__name__
        row["returned"] = instant()
        return row

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(invoke, "project", json.dumps(files))
        second = pool.submit(invoke, "explore")
        project = first.result()
        run_replay = project.get("exit") == 0 and project.get("output", {}).get("pinned") == pinned
        replay_result = invoke("replay", json.dumps(pinned)) if run_replay else {"role": "replay", "skipped": True}
        explore = second.result()
    interrupted = invoke("interrupt")
    verified = invoke("verify")
    replayed = replay_result.get("output", {})
    fresh = verified.get("output", {})
    seen_explore = explore.get("output", {})
    checks = {
        "project_publication": run_replay,
        "two_policies": replay_result.get("exit") == 0 and replayed.get("eligible") == GOLD and replayed.get("network_or_shell_attempts") == [],
        "fresh_reads_of_both_outputs": verified.get("exit") == 0 and fresh.get("pinned") == pinned and explore.get("exit") == 0 and fresh.get("explore") == seen_explore,
        "incomplete_withheld": interrupted.get("exit") == 41 and fresh.get("incomplete") == "withheld",
        "explore_source_found": seen_explore.get("status") == "ready" and bool(seen_explore.get("sources")),
    }
    return {"mode": mode, "run": run, "region": os.getenv("ARCHIL_REGION") if mode == "live" else None,
            "sdk": version("archil") if mode == "live" else None, "driver_sha256": digest(driver.read_bytes()),
            "calls": [project, explore, replay_result, interrupted, verified], "checks": checks}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "worker":
        print(json.dumps(worker(*sys.argv[2:])))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("mode", choices=["local", "live"])
        mode = parser.parse_args().mode
        if mode == "local":
            with tempfile.TemporaryDirectory() as directory:
                report = exercise(mode, Path(directory))
        else:
            if version("archil") != "0.26.0" or not all(os.getenv(k) for k in ("ARCHIL_API_KEY", "ARCHIL_REGION", "SIDEWORK_ARCHIL_DISK_ID")):
                sys.exit("Use archil 0.26.0 and the three environment settings from the runbook")
            report = exercise(mode, Path("/mnt/archil/workspace"))
        print(json.dumps(report, indent=2))
        sys.exit(0 if all(report["checks"].values()) else 1)
