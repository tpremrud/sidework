"""Collect or replay the two public Django release observations for Projects."""

import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from urllib.request import Request, urlopen


RELEASES = (
    ("5.2.8", "5.2", "https://docs.djangoproject.com/en/5.2/releases/5.2/#python-compatibility"),
    ("6.0", "6.0", "https://docs.djangoproject.com/en/6.0/releases/6.0/#python-compatibility"),
)


def now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.current = None
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.current is not None:
            self.paragraphs.append(" ".join("".join(self.current).split()))
            self.current = None


def fetch(url):
    request = Request(url, headers={"User-Agent": "SideWork/0.1 (project compatibility check)"})
    with urlopen(request, timeout=12) as response:
        content = response.read(1_000_001)
    if len(content) > 1_000_000:
        raise ValueError("document exceeds limit")
    return content


def collect(script, fetch_page=fetch):
    sources = []
    for release, series, url in RELEASES:
        row = {"django": release, "source": url, "verified": False, "passage": None, "error": None}
        try:
            content = fetch_page(url)
            parser = Paragraphs()
            parser.feed(content.decode())
            pattern = r"\bDjango " + re.escape(series) + r" supports Python ([^.]*?(?:\d+\.\d+).*?)(?=\.\s|\.$)"
            matches = (re.search(pattern, p) for p in parser.paragraphs)
            match = next((m for m in matches if m), None)
            if not match:
                raise ValueError("compatibility passage missing")
            minors = re.findall(r"\b3\.\d+\b", match.group(1))
            if not minors:
                raise ValueError("supported Python versions missing")
            row.update(passage=match.group(0) + ".", verified=True,
                       documented_python_minors=minors, documentSha256=sha(content))
        except (OSError, ValueError) as error:
            row["error"] = str(error)[:180]
        sources.append(row)
    checked = sum(row["verified"] for row in sources)
    record = {"observedAt": now(), "checked": checked, "total": len(sources), "sources": sources,
              "scriptSha256": sha(script.encode()), "sourceCalls": len(sources),
              "status": "ready" if checked == len(sources) else "incomplete" if checked else "failed"}
    return {**record, "snapshotId": sha(encoded(record))}


def check_snapshot(record, expected):
    fields = dict(record)
    stored = fields.pop("snapshotId")
    if stored != expected or sha(encoded(fields)) != expected:
        raise ValueError("saved source snapshot failed its digest check")


def replay(record, rules, script, run_id):
    if sha(script.encode()) != record["scriptSha256"]:
        raise ValueError("the selected check differs from the one pinned at collection")
    verified = [source for source in record["sources"] if source["verified"]]
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        program, evidence = directory / "check.py", directory / "evidence.json"
        program.write_text(script)
        evidence.write_bytes(encoded({"releases": verified}))
        proc = subprocess.run([sys.executable, "-I", str(program), "--evidence", str(evidence), *rules],
                              cwd=tmp, env={}, capture_output=True, timeout=10, check=True)
        output = json.loads(proc.stdout)
        answers = output["results"]
        if (output["evidence_sha256"] != sha(evidence.read_bytes()) or
                output["required_python_minors"] != rules or
                [r["django"] for r in answers] != [s["django"] for s in verified] or
                any(type(r["eligible"]) is not bool for r in answers)):
            raise ValueError("trusted check returned an invalid decision")
    return {**record, "runId": run_id, "completedAt": now(), "rule": rules,
            "sourceCalls": 0, "eligible": [r["django"] for r in answers if r["eligible"]]}


def publish(path, value):
    staged = path.with_suffix(".partial")
    with staged.open("xb") as f:
        f.write(encoded(value))
        f.flush()
        os.fsync(f.fileno())
    staged.rename(path)


def execute(action, folder, args):
    if action == "collect":
        folder.mkdir()
        record = collect(args["script"])
        publish(folder / "snapshot.json", record)
        return record
    record = json.loads((folder / "snapshot.json").read_bytes())
    check_snapshot(record, args["snapshotId"])
    if action == "read":
        raw = (folder / (args["runId"] + ".json")).read_bytes()
        if sha(raw) != args["sha256"]:
            raise ValueError("saved result differs from its execution receipt")
        return json.loads(raw)
    if action != "replay":
        raise ValueError("unknown research operation")
    result = replay(record, args["rules"], args["script"], args["runId"])
    publish(folder / (args["runId"] + ".json"), result)
    return result


if __name__ == "__main__":
    print(json.dumps(execute(sys.argv[1], Path(sys.argv[2]), json.loads(sys.argv[3]))))
