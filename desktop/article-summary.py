"""Make one extract from the accepted article. Reuse it while both digests match."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


def read_record(path, limit):
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > limit:
        raise ValueError("Unavailable article record")
    return json.loads(path.read_text(encoding="utf-8"))


def extract(body):
    boundary = r"(?<=[.!?])\s+(?=[A-Z])"
    first = re.split(boundary, body[0], 1)[0]
    last = re.split(boundary, body[-1])[-1]
    if not first or not last or len(first) + len(last) > 400 or first == last:
        raise ValueError("No short extract available")
    return [first, last]


def produce(root, url, version, algorithm, origin):
    if not stat.S_ISDIR(root.lstat().st_mode) or not re.fullmatch(r"[0-9a-f]{64}", version):
        raise ValueError("Invalid article version")
    if not re.fullmatch(r"[0-9a-f]{64}", algorithm):
        raise ValueError("Invalid worker version")
    record = read_record(root / (version + ".json"), 32_768)
    body = record.get("body")
    if (record.get("url") != url or not isinstance(body, list) or len(body) < 2
            or sha256("\n\n".join(body).encode()).hexdigest() != version):
        raise ValueError("No matching body")
    target = root / f"{version}.{algorithm}.summary.json"
    identity = dict(source=url, bodyHash=version, algorithmHash=algorithm, method="opening-and-closing", origin=origin)
    try:
        saved = read_record(target, 8192)
        first, last = saved["extracts"]
        if (all(saved.get(key) == value for key, value in identity.items())
                and isinstance(saved["extracts"], list)
                and all(isinstance(s, str) and s for s in (first, last))
                and first != last and len(first) + len(last) <= 400
                and body[0].startswith(first) and body[-1].endswith(last)
                and saved["extractHash"] == sha256((first + "\n" + last).encode()).hexdigest()):
            return {"outcome": "cached", "extractHash": saved["extractHash"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    excerpts = extract(body)
    checksum = sha256("\n".join(excerpts).encode()).hexdigest()
    result = dict(identity, extracts=excerpts, extractHash=checksum,
                  createdAt=datetime.now(timezone.utc).isoformat())
    temp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False)
    try:
        with temp:
            json.dump(result, temp, ensure_ascii=False, sort_keys=True)
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temp.name, target)
    finally:
        Path(temp.name).unlink(missing_ok=True)
    return {"outcome": "created", "extractHash": checksum}


if __name__ == "__main__":
    try:
        folder, source, digest = sys.argv[1:]
        worker = sha256(Path(__file__).read_bytes()).hexdigest()
        print(json.dumps(produce(Path(folder), source, digest, worker, "Local")))
    except (OSError, ValueError, TypeError, AttributeError):
        sys.exit("Summary unavailable")
