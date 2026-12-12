"""Exercise the offline search decision through real terminal input and saved files."""
import os
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
first = runpy.run_path(str(ROOT / "desktop/test/first-minute.py"))
terminal, controls = (first["HELPERS"][name] for name in ("terminal", "controls"))
PACKET = Path("experiments/search/review/fixtures/historical-us-v1.json")
SUMMARY = Path("experiments/search/evidence/scale-1000/summary.json")
SIZES = ((34, 18), (95, 28))


def choose_review(see, press):
    first_frame = see("› Snake", "Enter View restore")
    assert "Review search changes" in first_frame, first_frame
    for title in ("Treasury", "Django", "Connect to Archil", "Run experiment"):
        press(b"j", "› " + title)
    return press(b"j", "› Review search changes", "Enter Check saved US results")


def missing(app, library, width, height):
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        choose_review(see, press)
        failed = press(b"\r", "Search evidence unavailable", "Enter retry", "Esc back")
        assert "losses" not in failed and "PRIVATE" not in failed, failed
        press(b"\t", "Reading list", "Earthrise")
        press(b"\t", "Search evidence unavailable")
        press(b"\x1b", "› Review search changes")
        press(b"k", "› Run experiment")
    print(f"PASS {width}×{height} · missing evidence, Explore return and neighboring experiment")


def save(width, name, text):
    if folder := os.environ.get("SEARCH_REVIEW_FRAMES"):
        (Path(folder) / f"{width}-{name}.txt").write_text(text + "\n")


def inspect(app, library, width, height):
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        save(width, "projects", choose_review(see, press))
        overview = press(b"\r", "107 losses", "114 gains", "1,455", "8,956", "US", "0 model calls",
                         "pink lights", "sewing machine", "Enter inspect", "Esc back")
        save(width, "overview", overview)
        loss = press(b"\r", "pink lights", "Old #1", "Exact", "New #1", "Irrelevant", "Led Strip", "Curtains")
        save(width, "loss", loss)
        press(b"\x1b", "107 losses")
        press(b"j", "› Win")
        win = press(b"\r", "husqvarna", "viking", "Complement", "Exact", "Foot Book", "Jade 20")
        assert "sewing machines husqvarna viking" in " ".join(win.split()), win
        save(width, "win", win)
        press(b"\x1b", "› Win")
        receipt = press(b"i", "Amazon", "181,701", "1,455", "0.6951", "0.6986")
        save(width, "receipt", receipt)
        press(b"\x1b", "› Win")
        press(b"\x1b", "› Review search changes")
    print(f"PASS {width}×{height} · historical US comparison, both first results and source")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        app = Path(tmp) / "app"
        first["copy_app"](app)
        # Never damage real files through first-minute's runtime symlink.
        (app / "runtime").unlink()
        shutil.copytree(ROOT / "runtime", app / "runtime", ignore=shutil.ignore_patterns(
            "__pycache__", ".venv", "node_modules", "search_review.py"))
        (app / "runtime/search_review.py").write_text("raise SystemExit('PRIVATE')\n")
        for width, height in SIZES:
            missing(app, app / f"profile-{width}", width, height)
        if (ROOT / "runtime/search_review.py").exists():
            shutil.copyfile(ROOT / "runtime/search_review.py", app / "runtime/search_review.py")
            for path in (PACKET, SUMMARY):
                (app / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / path, app / path)
            for width, height in SIZES:
                inspect(app, app / f"profile-{width}", width, height)
        else:
            print("SKIP historical comparisons · install the offline search verifier and packet")
