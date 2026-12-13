"""Exercise the offline search decision through real terminal input and saved files."""
import json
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
        assert "221 flagged" in overview and "1,234 outside" in overview, overview
        assert "Two cases" in overview or "two examples" in overview, overview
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
        assert "Loss" in receipt and "reverse" in receipt and "1,234 outside" in receipt, receipt
        save(width, "receipt", receipt)
        press(b"\x1b", "› Win")
        press(b"\x1b", "› Review search changes")
    print(f"PASS {width}×{height} · historical US comparison, both first results and source")



def decision(app, library, width, height):
    state = library / "search-review/review.json"
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        choose_review(see, press)
        press(b"\r", "107 losses", "p Pin win", "r Irrelevant only")
        press(b"j", "› Win")
        press(b"p", "› Win", "Pinned", "107 losses", "p Unpin")
        original = json.loads(state.read_bytes())
        assert original["pin"] == original["focus"] == "us:91984"
        assert original["rule"] == "priority" and original["loss"] == "us:80253"
        assert state.stat().st_mode & 0o077 == 0
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        choose_review(see, press)
        press(b"\r", "› Win", "Pinned", "107 losses")
        smaller = press(b"r", "› Win", "80 losses", "75 gains", "Pinned", "Outside filter",
                        "pink lights", "r Original rule")
        assert "155 flagged" in smaller and "1,300 outside" in smaller, smaller
        assert "1,234" not in smaller and "114 gains" not in smaller, smaller
        save(width, "narrow", smaller)
        newer = json.loads(state.read_bytes())
        assert newer["rule"] == "irrelevant" and newer["pin"] == original["pin"]
        assert newer["grades"]["priority"] == original["grades"]["priority"]
        assert newer["grades"]["irrelevant"] != original["grades"]["priority"]
        receipt = press(b"i", "1,300 outside", "irrelevant only", "80 losses", "75 gains")
        assert "complement" not in receipt, receipt
        save(width, "narrow-rule", receipt)
        hashes = press(b"\x1b[F", "Local first grade", "Local current grade")
        assert newer["grades"]["priority"] in "".join(hashes.split()), hashes
        press(b"\x1b", "› Win", "Outside filter")
        press(b"\r", "Jade 20", "Outside filter")
        press(b"\t", "Reading list")
        press(b"\t", "Jade 20", "Outside filter")
        press(b"\x1b", "80 losses", "› Win")
        press(b"k", "› Loss", "Pinned")
        press(b"\r", "Irrelevant", "Curtains")
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        choose_review(see, press)
        reopened = press(b"\r", "› Loss", "80 losses", "Pinned", "Outside filter")
        save(width, "return", reopened)
        press(b"r", "› Loss", "107 losses", "114 gains", "Pinned")
        assert json.loads(state.read_bytes())["grades"] == newer["grades"]
        press(b"p", "p Pin win")
        assert json.loads(state.read_bytes())["pin"] is None
    print(f"PASS {width}×{height} · saved pin, both grades, focus, fresh processes and explicit unpin")


def damage(app, library, width, height):
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        choose_review(see, press)
        press(b"\r", "107 losses")
        press(b"p", "Pinned")
        for path in (app / PACKET, app / SUMMARY, library / "search-review/review.json"):
            good = path.read_bytes()
            path.write_bytes(good[:-2] + b"!")
            error = see("unavailable", "Enter retry")
            assert not any(s in error for s in ("107 losses", "114 gains", "Pinned", "0.6986")), error
            assert path.read_bytes() == good[:-2] + b"!"
            if path == app / PACKET:
                save(width, "damaged", error)
            path.write_bytes(good)
            press(b"\r", "107 losses", "Pinned")
    print(f"PASS {width}×{height} · damaged packet, original summary and saved pin, then restore")


def stage(app):
    first["copy_app"](app)
    shutil.copyfile(ROOT / "desktop/search-review-save.py", app / "desktop/search-review-save.py")
    # Never damage real files through first-minute's runtime symlink.
    (app / "runtime").unlink()
    shutil.copytree(ROOT / "runtime", app / "runtime", ignore=shutil.ignore_patterns(
        "__pycache__", ".venv", "node_modules", "search_review.py"))


def install_evidence(app):
    shutil.copyfile(ROOT / "runtime/search_review.py", app / "runtime/search_review.py")
    for path in (PACKET, SUMMARY):
        (app / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, app / path)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        app = Path(tmp) / "app"
        stage(app)
        (app / "runtime/search_review.py").write_text("raise SystemExit('PRIVATE')\n")
        for width, height in SIZES:
            missing(app, app / f"profile-{width}", width, height)
        if (ROOT / "runtime/search_review.py").exists():
            install_evidence(app)
            for width, height in SIZES:
                inspect(app, app / f"profile-{width}", width, height)
                decision(app, app / f"decision-{width}", width, height)
                damage(app, app / f"damage-{width}", width, height)
        else:
            print("SKIP historical comparisons · install the offline search verifier and packet")
