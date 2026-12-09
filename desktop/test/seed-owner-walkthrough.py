"""Print the path of a new local SideWork library for the two desktop walkthroughs."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
JOBS = ROOT / "s3jobs"


def main():
    data = Path(tempfile.mkdtemp(prefix="sidework-owner-"))
    snapshot = data / "research" / "snapshots" / str(uuid4())
    result = data / "research" / "results" / (str(uuid4()) + ".json")
    snapshot.mkdir(parents=True)
    capture = json.loads((JOBS / "live-project-evidence.json").read_text())["capture"]
    (snapshot / "snapshot.json").write_text(json.dumps({
        "record": capture, "backend": "local", "locator": None,
    }))
    env = {**os.environ, "SIDEWORK_DATA_DIR": str(data)}
    subprocess.run(
        [sys.executable, "-B", str(JOBS / "project.py"), "replay", "--backend", "local",
         "--snapshot", str(snapshot), "--expect-snapshot", capture["snapshotId"],
         "--rule", "3.11", "--rule", "3.12", "--out", str(result)],
        env=env, check=True, stdout=subprocess.DEVNULL,
    )
    discovery = json.loads((JOBS / "evidence" / "archil-reading-brief.json").read_text())
    paper = next(item for item in discovery["articles"] if item["title"].startswith("MQSim 2.0"))
    subprocess.run(
        [sys.executable, "-B", str(JOBS / "feed.py"), "import"],
        input=paper["url"] + "\t" + paper["title"], text=True,
        env=env, check=True, stdout=subprocess.DEVNULL,
    )
    print(data)


if __name__ == "__main__":
    main()
