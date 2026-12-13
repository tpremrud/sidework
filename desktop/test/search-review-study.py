"""Keep the withheld 200-pair trial distinct from the historical search comparison."""
import hashlib
import json
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory

helpers = runpy.run_path(str(Path(__file__).with_name("search-review.py")))
ROOT = helpers["ROOT"]
controls, terminal = helpers["controls"], helpers["terminal"]
save = helpers["save"]
STUDY = helpers["PACKET"].with_name("study-us-v2.json")


def check(app, library, width, height):
    packet = app / STUDY
    source = packet.read_bytes()
    rows = json.loads(source)["queue"]
    expected = [row["id"] for row in rows]
    assert len(expected) == len(set(expected)) == 20
    with terminal(app, library, width, height) as fd:
        see, press = controls(fd, width, height)
        helpers["choose_review"](see, press)
        press(b"\r", "107 losses", "s Trial")
        press(b"j", "› Win")
        press(b"p", "Pinned")
        press(b"r", "80 losses", "Outside filter")
        state = library / "search-review/review.json"
        saved = state.read_bytes()
        original = press(b"s", "Verdict withheld", "400 delivered", "399 valid", "Incomplete", "199 of 200",
                         "102%", "1 manual", "3 losses", "1 gain", "8 tied", "pair-117", "Enter inspect")
        assert "8,956" not in original and "80 losses" not in original, original
        assert "0 model calls here" in original, original
        if width >= 90:
            assert "training sample" in original and "development" not in original, original
        save(width, "trial", original)
        detail = press(b"\r", "Manual", "color changing ink", "Substitute", "Exact", "102%")
        save(width, "manual", detail)
        press(b"\x1b", "pair-117", "3 losses")
        press(b"e", "pair-148", "18/20", "3 losses")
        puzzle = press(b"\r", "thomas the train puzzle", "tie", "Exact", "Irrelevant", "Puzzle", "Coloring")
        save(width, "puzzle", puzzle)
        press(b"\x1b", "pair-148")
        second = press(b"r", "pair-148", "18/20", "2 losses", "1 gain", "Verdict withheld", "8 tied")
        save(width, "trial-narrow", second)
        press(b"i", "199 of 200", "188", "8 of 19", "102%", "withheld")
        press(b"\x1b", "pair-148")
        press(b"\x1b[H", "pair-117")
        visited = [expected[0]]
        for item in expected[1:]:
            page = press(b"j", item, "Verdict withheld", "2 losses")
            visited.append(next(key for key in expected if key in page))
            if item == expected[1]:
                redacted = press(b"\r", item, "Labels only", "Exact", "Complement")
                assert "calligraphy" not in redacted and "thomas" not in redacted
                press(b"\x1b", item, "Verdict withheld")
        assert visited == expected
        assert hashlib.sha256((json.dumps(visited, separators=(",", ":")) + "\n").encode()).hexdigest() == (
            "d7b58cdf65bd197beba536a39d2324466f186edb4bfa7c670b3a67718c371dd4")
        press(b"\t", "Reading list")
        press(b"\t", expected[-1], "2 losses", "Verdict withheld")
        packet.write_bytes(source.replace(b"pair-117", b"pair-118", 1))
        blocked = see("Trial evidence unavailable", "Enter retry")
        assert not any(s in blocked for s in ("losses", "399", "withheld", "107")), blocked
        packet.write_bytes(source)
        press(b"\r", "Verdict withheld", expected[-1], "2 losses")
        final = press(b"\x1b", "80 losses", "Pinned", "› Win", "Outside filter")
        assert state.read_bytes() == saved and "199 of 200" not in final
        print(f"PASS {width}×{height} · withheld study, manual slot, tied loss, all 20 IDs, recheck and historical return")


if __name__ == "__main__":
    if not (ROOT / STUDY).exists():
        print("SKIP study · install the separately verified public study fixture")
    else:
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            helpers["stage"](app)
            helpers["install_evidence"](app)
            shutil.copyfile(ROOT / STUDY, app / STUDY)
            for width, height in helpers["SIZES"]:
                check(app, app / f"study-{width}", width, height)
