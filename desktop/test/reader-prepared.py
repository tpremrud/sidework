"""Walk saved summaries through the real Explore UI in a disposable library."""

import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PTY = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))
SOURCES = json.loads((ROOT / "desktop/articles/summaries.json").read_text())
PUBLISHERS = ["Cloudflare", "GitHub", "Anthropic", "Google Search", "NASA JPL"]
OTHER = "https://www.jpl.nasa.gov/news/zzz-another-story/"


def check(width, height):
    urls = sorted(row["url"] for row in SOURCES)
    assert len(set(urls)) == len(PUBLISHERS)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, "-B", "s3jobs/feed.py", "import"], cwd=ROOT,
                       input="\n".join(urls + [OTHER]), text=True, stdout=subprocess.DEVNULL,
                       check=True, env=dict(os.environ, SIDEWORK_DATA_DIR=tmp))
        with PTY["terminal"](ROOT, Path(tmp), width, height) as fd:
            see, press = PTY["controls"](fd, width, height)
            see("Daily project brief")
            press(b"\t", "Earthrise")
            for i, (url, publisher) in enumerate(zip(urls, PUBLISHERS)):
                saved = press(b"x" if not i else b"j", "Saved", "Summary", publisher)
                assert "Link only" not in saved and "Still unavailable" not in saved, saved
                frame = press(b"\r", publisher, "SIDEWORK SUMMARY")
                assert "NASA TEXT" not in frame and "Still unavailable" not in frame, frame
                if width == 34:
                    end = press(b"\x1b[F", "ORIGINAL")
                else:
                    end = frame
                assert url in "".join(end.split()), end
                press(b"\t", "Daily project brief")
                back = press(b"\t", "ORIGINAL")
                assert back.splitlines()[2:-3] == end.splitlines()[2:-3], back
                press(b"\x1b", "Saved")
            press(b"j", "Link only")
            press(b"\t", "Daily project brief")


if __name__ == "__main__":
    for size in ((34, 18), (95, 28)):
        check(*size)
        print("PASS", size)
