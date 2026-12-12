"""Jump through recorded detail and history without invoking the next primary action."""
from pathlib import Path
import json
import os
import runpy
import tempfile

ROOT = Path(__file__).resolve().parents[2]
helper = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))
home, end = b"\x1b[H", b"\x1b[F"
page_down, page_up = b"\x1b[6~", b"\x1b[5~"


def check(library, width, height):
    replacement = ROOT / "snake/recovery/trial-3/trace.json"
    with helper["terminal"](ROOT, library, width, height, with_resize=True) as (fd, resize):
        see, press = helper["controls"](fd, width, height)

        see("› Snake", "Enter View restore")
        top = press(b"\r", "3 rounds matched", "Home/End")
        if width == 34:
            bottom = press(end + b"\x1b[13u", "Compare Treasury")
            press(home, "3 rounds matched")
            press(page_down, "Compare Treasury")
            press(page_up, "3 rounds matched")
            if replacement.exists():
                assert "Move 3 saved" in bottom and "copy rejected" in bottom
        elif replacement.exists():
            # All the evidence already fits at this size. End must leave it on the same card.
            assert "Move 3 saved" in top and "copy rejected" in top
            os.write(fd, end)
            # When End is a no-op, Ink may send only a cursor escape, with no new frame.
            resize(width - 1, height)
            helper["read_frame"](fd, width - 1, height, lambda frame: "copy rejected" in frame)
            resize(width, height)
            see("Move 3 saved", "copy rejected", "─" * (width - 4))
        history = press(b"l", "Snake trace excerpt", "Home/End")
        if replacement.exists():
            trace = json.loads(replacement.read_text())
            bottom = press(end, "Same SHA-256 before launch", "After move 3")
            assert trace["beforeLaunchDigest"] in "".join(bottom.split())
            assert trace["next"]["save"] in "".join(bottom.split())
        elif "Verifier revision" not in history:
            press(end, "Verifier revision")
        if replacement.exists() or "Verifier revision" not in history:
            press(home, "Snake trace excerpt")
        press(b"\x1b", "3 rounds matched")
        press(b"\r", "Treasury", "Check both on this Mac")
        press(b"\r", "Checked on this Mac")
        press(end, "Verifier record SHA-256")
        press(home, "Checked on this Mac")
        print(f"PASS {width}×{height} · Home/End, paging and guarded confirmation")


if __name__ == "__main__":
    for size in ((34, 18), (95, 28)):
        with tempfile.TemporaryDirectory() as directory:
            check(Path(directory), *size)
