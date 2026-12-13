"""Read recorded Archil evidence locally, then change each saved artifact in isolation."""
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory

helpers = runpy.run_path(str(Path(__file__).with_name("search-review.py")))
ROOT = helpers["ROOT"]
controls, terminal = helpers["controls"], helpers["terminal"]
save = helpers["save"]
DISK = Path("experiments/review-disk")


def check(app, profile, width, height):
    with terminal(app, profile, width, height) as fd:
        see, press = controls(fd, width, height)
        helpers["choose_review"](see, press)
        press(b"\r", "107 losses")
        press(b"p", "Pinned")
        press(b"i", "d Recorded Disk", "107 losses")
        first = press(b"d", "Archil Disk", "Recorded", "4 distinct boots", "read-only",
                      "107 → 80", "114 → 75", "0 new model calls", "939", "6,763,001")
        save(width, "disk", first)
        end = press(b"\x1b[F", "Disk first grade", "Trace", "248139f9", "1df1e685")
        assert "Incomplete trial · 199 of 200" in end, end
        save(width, "disk-hashes", end)
        for name in ("trace.json", "receipt.json"):
            file = app / DISK / name
            original = file.read_bytes()
            file.write_bytes(original[:-1] + b"!")
            invalid = see("Disk evidence unavailable", "Enter retry")
            assert not any(x in invalid for x in ("939", "107", "6,763", "Recorded check")), invalid
            save(width, "disk-invalid", invalid)
            file.write_bytes(original)
            press(b"\r", "Recorded", "939", "4 distinct boots")
        press(b"\x1b", "d Recorded Disk", "107 losses")
        press(b"\x1b", "Pinned", "107 losses")
        press(b"r", "80 losses", "Outside filter")
        state = profile / "search-review/review.json"
        previous = state.read_bytes()
        press(b"i", "80 losses", "d Recorded Disk")
        press(b"d", "Recorded", "107 → 80")
        press(b"\t", "Reading list")
        trace = app / DISK / "trace.json"
        held = trace.rename(trace.with_suffix(".held"))
        press(b"\t", "Disk evidence unavailable")
        held.rename(trace)
        press(b"\r", "Recorded", "939")
        press(b"\x1b", "80 losses", "d Recorded Disk")
        press(b"\x1b", "Pinned", "80 losses", "Outside filter")
        assert state.read_bytes() == previous
    print(f"PASS {width}×{height} · recorded Disk, either rule, trace and receipt damage, passive return")


if __name__ == "__main__":
    if not (ROOT / DISK / "receipt.json").is_file():
        print("SKIP Disk · recorded proof not installed")
    else:
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            helpers["stage"](app)
            helpers["install_evidence"](app)
            (app / DISK).mkdir(parents=True)
            for name in ("receipt.json", "trace.json"):
                shutil.copyfile(ROOT / DISK / name, app / DISK / name)
            for width, height in helpers["SIZES"]:
                check(app, app / f"disk-{width}", width, height)
