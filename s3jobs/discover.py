"""Collect up to three source links for one explicitly followed interest."""

import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def clean(text, limit=300):
    return " ".join(
        "".join(c for c in str(text) if unicodedata.category(c)[0] != "C").split()
    )[:limit]


def parse(data):
    frames = [
        line[5:].strip() for line in data.splitlines() if line.startswith("data:")
    ]
    messages = [json.loads(frame) for frame in frames] if frames else [json.loads(data)]
    message = next((m for m in messages if m.get("id") == 3), {})
    result = message.get("result", {})
    if "error" in message or result.get("isError") or "content" not in result:
        raise ValueError("The discovery service returned an error")
    rows = []
    for block in result["content"]:
        current = {}
        for line in block.get("text", "").splitlines() + ["Title: "]:
            field = re.match(
                r"^\s*(?:[-#*\s]+)?(Title|URL|Published Date)\s*:\s*\**\s*(.*?)\s*$",
                line,
                re.I,
            )
            if field:
                key, value = (
                    field.group(1).lower(),
                    field.group(2).strip("* ").strip("<> "),
                )
                if key == "title":
                    if current.get("url") and current.get("title"):
                        rows.append(current)
                    current = {"title": clean(value)}
                elif (
                    key == "url"
                    and urlsplit(value).scheme == "https"
                    and len(value) <= 8192
                ):
                    current["url"] = value
                elif key == "published date":
                    current["published"] = clean(value, 40)
    if not rows:
        raise ValueError("The discovery service returned no attributable links")
    return rows[:3]


def collect(topic):
    body = {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "web_search_exa",
            "arguments": {
                "query": f"Recent technical articles on {topic}",
                "objective": "Find primary engineering publications. Return titles, source URLs and publication dates when known.",
                "numResults": 3,
            },
        },
    }
    req = Request(
        "https://mcp.exa.ai/mcp",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "SideWork-Explore/1.0",
        },
    )
    with urlopen(req, timeout=20) as response:
        raw = response.read(256 * 1024 + 1)
    if len(raw) > 256 * 1024:
        raise ValueError("Discovery response was too large")
    return {
        "topic": topic,
        "observed": datetime.now(timezone.utc).isoformat(),
        "articles": parse(raw.decode()),
    }


def remote(role, path, arg):
    if role == "write":
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(collect(arg), sort_keys=True).encode()
        with path.open("xb") as out:
            out.write(raw)
        return hashlib.sha256(raw).hexdigest()
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != arg:
        raise ValueError("Saved reading brief changed")
    return json.loads(raw)


if __name__ == "__main__":
    print(json.dumps(remote(sys.argv[1], Path(sys.argv[2]), sys.argv[3])))
