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


MAX_RESULTS = 3


def clean(text, limit=300):
    return " ".join(
        "".join(c for c in str(text) if unicodedata.category(c)[0] != "C").split()
    )[:limit]


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate fields in source response")
    return fields


def parse(data):
    frames = [
        line[5:].strip() for line in data.splitlines() if line.startswith("data:")
    ]
    messages = [json.loads(frame, object_pairs_hook=unique_fields) for frame in (frames or [data])]
    replies = [m for m in messages if isinstance(m, dict) and m.get("id") == 3]
    if len(replies) != 1 or "error" in replies[0] or replies[0].get("isError", False) is not False:
        raise ValueError("The discovery service returned an error")
    result = replies[0].get("result")
    if (
        not isinstance(result, dict)
        or result.get("isError", False) is not False
        or "error" in result
        or not isinstance(result.get("content"), list)
        or (not result["content"] and result.get("structuredContent") is not None)
    ):
        raise ValueError("The discovery service returned an error")
    rows = []
    for block in result["content"]:
        if (
            not isinstance(block, dict)
            or block.get("type", "text") != "text"
            or not isinstance(block.get("text"), str)
        ):
            raise ValueError("Invalid discovery content")
        current = None
        in_excerpt = False
        for line in block["text"].splitlines():
            field = re.match(
                r"^\s*(?:[-#]+\s*|\*\s+)?(\*{0,2})(Title|URL|Published Date|Text)"
                r"(?:\1\s*:|\s*:\1)\s*(.*?)\s*$", line, re.I,
            )
            if not field:
                continue
            key, value = field.group(2).lower(), field.group(3)
            if key == "text":
                if current is None or "url" not in current:
                    raise ValueError("Missing attribution before source excerpt")
                in_excerpt = True
                continue
            for wrapper in ("**", "*"):
                if value.startswith(wrapper) and value.endswith(wrapper):
                    value = value[len(wrapper):-len(wrapper)].strip()
                    break
            if key == "title":
                in_excerpt = False
                current = {"title": clean(value)}
                rows.append(current)
                continue
            name = "url" if key == "url" else "published"
            if current is None or in_excerpt or name in current:
                raise ValueError("Ambiguous source attribution")
            if name == "url":
                if value.startswith("<") and value.endswith(">"):
                    value = value[1:-1]
                url = urlsplit(value)
                if url.scheme != "https" or not url.hostname or len(value) > 8192:
                    raise ValueError("Invalid source URL")
                current["url"] = value
            else:
                current["published"] = clean(value, 40)
        if current is None:
            raise ValueError("Missing source attribution")
    if any(not row.get("url") or not row["title"] for row in rows):
        raise ValueError("Incomplete source attribution")
    if len(rows) > MAX_RESULTS:
        raise ValueError("More sources than requested")
    return rows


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
                "numResults": MAX_RESULTS,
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
