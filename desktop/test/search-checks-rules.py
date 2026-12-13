"""Recount a saved candidate using approved IDs without changing the task, reply or protected case."""
import json
import os
import subprocess
import sys
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

errors = runpy.run_path(str(Path(__file__).with_name("search-checks-errors.py")))
H, ROOT, cli, candidate, open_sets = (errors[k] for k in ("H", "ROOT", "cli", "candidate", "open_sets"))


def sample(profile):
    cases = ROOT / "examples/search-checks/golden.jsonl"
    rows = [json.loads(line) for line in cases.read_text().splitlines()]
    rows[0]["alternatives"] = ["lamp-navy"]
    rows[1]["alternatives"] = ["kettle-glass"]
    source = profile.parent / "source.jsonl"
    source.write_text("".join(json.dumps(row) + "\n" for row in rows))
    run = cli(profile, "import", source, "--name", "Weekly release")["run_id"]
    source.unlink()
    return run


def recount(profile, size):
    run = sample(profile)
    task = cli(profile, "export", run)
    assert all(set(row) == {"id", "query"} for row in task["rows"])
    first = candidate(profile, run, dict(lamp="lamp-navy", kettle="kettle-glass", chair="chair-metal", mug="mug-white"))
    assert first["matched"] == 1
    second = candidate(profile, run, dict(lamp="lamp-blue", kettle="kettle-steel"), 2)
    store = profile / "search-checks" / run
    original = {p.name:p.read_bytes() for p in store.iterdir()}
    state = profile / "search-checks-view" / run / "review.json"
    with open_sets(profile, size) as (_, press):
        press(b"\r", "Target IDs", "After · 2/5", "3/5 before", "a Accepted", "› 1/5 · Lost")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #2")
        press(b"a", "Accepted IDs", "a Target", "4/5 before", "› 2/5 · Right twice", "Pinned #2")
        press(b"a", "Target IDs", "› 2/5 · Gained", "Pinned #2")
        target = press(b"c", "V1 · 1/5 match this set", "Incomplete · 4 of 5", "Pinned #2 · Lost win",
                       "Target IDs", "a Accepted", "3/5", "New v2")
        accepted = press(b"a", "V1 · 3/5 match this set", "Incomplete · 4 of 5", "Pinned #2 · Still right",
                         "Accepted IDs", "a Target", "1/5", "New v2", "New losses 1")
        H["save"](size[0], "one-target", target)
        H["save"](size[0], "one-accepted", accepted)
        press(b"\r", "Accepted IDs", "Expected · kettle-steel", "Actual · kettle-glass", "Also accepted")
        press(b"\t", "Reading list")
        press(b"\t", "Accepted IDs", "Actual · kettle-glass")
        press(b"\x1b", "V1 · 3/5", "Pinned #2")
        press(b"k", "› 1/5 · Fixed loss", "lamp-navy")
        saved = json.loads(state.read_bytes())
        assert saved["rule"] == "accepted" and saved["candidate"] == first["candidate_id"]
    with open_sets(profile, size) as (_, press):
        press(b"\r", "Accepted IDs", "V1 · 3/5", "› 1/5 · Fixed loss", "New v2", "Pinned #2")
        press(b"a", "Target IDs", "V1 · 1/5", "› 1/5 · Wrong", "Pinned #2 · Lost win")
        press(b"a", "Accepted IDs", "V1 · 3/5", "› 1/5 · Fixed loss")
        press(b"w", "› 2/5 · Still right")
        press(b"j", "› 3/5 · New regression", "chair-metal")
        press(b"a", "Target IDs", "› 3/5 · New regression", "chair-metal")
        press(b"c", "V2 · 2/5", "› 3/5 · Missing")
        press(b"a", "Accepted IDs", "V2 · 2/5", "Missing 3", "› 3/5 · Missing")
        assert json.loads(state.read_bytes())["candidate"] == second["candidate_id"]
    assert task == cli(profile, "export", run)
    assert original == {p.name:p.read_bytes() for p in store.iterdir()}
    print("PASS", size, "· target 1/5 to accepted 3/5, fixed loss, protected win, real miss, same V1 on restart")


def resize_grade(profile, size):
    run = sample(profile)
    candidate(profile, run, {"lamp":"lamp-navy"})
    path = profile / "search-checks" / run / "candidate-1.json"
    clean = path.read_bytes()
    other = next(dim for dim in H["SIZES"] if dim != size)
    with H["terminal"](ROOT, profile, *size, with_resize=True) as (fd, resize):
        see, press = H["controls"](fd, *size)
        errors["checks"]["choose"](see, press)
        press(b"\r", "a Accepted")
        press(b"c", "V1 · 0/5", "a Accepted 1/5")
        press(b"a", "V1 · 1/5", "a Target 0/5")
        path.write_bytes(b"")
        try:
            resize(*other)
            read, retry = H["controls"](fd, *other)
            fresh = read("SideWork")
            assert "/5" not in fresh and "lamp-navy" not in fresh and "a Target" not in fresh, fresh
            if "Checks unavailable" not in fresh:
                read("Checks unavailable")
        finally:
            path.write_bytes(clean)
        retry(b"r", "V1 · 1/5", "a Target 0/5")
        resize(*size)
        see("V1 · 1/5", "a Target 0/5", "Accepted IDs", "lamp-navy")
    print("PASS", size, "· direct resize withdraws both totals before the next usable frame")


def invalidated(profile, size):
    run = sample(profile)
    candidate(profile, run, {"lamp":"lamp-navy", "kettle":"kettle-glass"})
    store = profile / "search-checks" / run
    decision = profile / "search-checks-view" / run / "review.json"
    with open_sets(profile, size) as (see, press):
        press(b"\r", "a Accepted")
        press(b"c", "V1 · 0/5", "a Accepted 2/5")
        press(b"a", "V1 · 2/5", "a Target 0/5")
        expected = decision.read_bytes()
        for path in (store / "candidate-1.pin", store / "candidate-1.json", store / "snapshot.json"):
            body = path.read_bytes()
            press(b"\t", "Reading list")
            path.write_bytes(body[:-3] + b"X" + body[-2:])
            try:
                hidden = press(b"\t", "Checks unavailable")
                assert "a Target" not in hidden and "a Accepted" not in hidden and "/5" not in hidden, hidden
                assert expected == decision.read_bytes()
            finally:
                path.write_bytes(body)
            press(b"r", "V1 · 2/5", "a Target 0/5")
        press(b"\r", "Actual · lamp-navy")
        path = store / "snapshot.json"
        body = path.read_bytes()
        path.write_bytes(body.replace(b"lamp-navy", b"lamp-pink"))
        try:
            hidden = see("Checks unavailable")
            assert "lamp-navy" not in hidden and "Actual" not in hidden and "2/5" not in hidden
        finally:
            path.write_bytes(body)
        press(b"r", "V1 · 2/5", "a Target 0/5")
        assert expected == decision.read_bytes()
    print("PASS", size, "· damaged replies and approved IDs withdraw both totals, exact restore keeps the rule")


def demo(profile, size):
    seed = [sys.executable, "-IB", "examples/release-review/replay.py"]
    def load():
        return subprocess.run(seed, check=True, cwd=ROOT, env=dict(os.environ, SIDEWORK_DATA_DIR=str(profile)),
                   timeout=20, text=True, capture_output=True).stdout
    report = load()
    assert report == load() and "49/100 target IDs" in report and "51/100 accepted IDs" in report
    identity = cli(profile, "list")["runs"][0]["run_id"]
    assert f"Run {identity}\n" in report
    store = profile / "search-checks" / identity
    before = {path.name:path.read_bytes() for path in store.iterdir()}
    original = cli(profile, "show", identity)
    assert original["before_matches"] == original["after_matches"] == 50
    chosen = original["latest_candidate_id"]
    view = profile / "search-checks-view" / identity / "review.json"
    with open_sets(profile, size) as (_, press):
        first = press(b"\r", "Catalog replay", "Target IDs", "After · 50/100", "50/100 before", "25 lost", "25 gained",
                      "› 1/100 · Lost", "LED-strips", "curtains", "Pink lights")
        H["save"](size[0], "catalog", first)
        press(b"w", "› 2/100 · Gained", "Viking sewing machine", "p Pin win")
        press(b"p", "Pinned #2", "p Unpin")
        press(b"k", "› 1/100 · Lost", "Pinned #2")
        undo = press(b"c", "V1 · 50/100", "Losses fixed 25", "Wins lost 25", "Pinned #2 · Lost win", "c New v2")
        target = press(b"c", "V2 · 49/100", "6 · Wins lost 6", "New losses 1", "› 1/100 · Fixed loss",
                       "Pinned #2 · Still right", "Target IDs", "a Accepted 51/100")
        accepted = press(b"a", "V2 · 51/100", "› 1/100 · Fixed loss", "Pinned #2 · Still right",
                         "Accepted IDs", "a Target 49/100")
        for key, frame in [("undo", undo), ("target", target), ("accepted", accepted)]:
            H["save"](size[0], key, frame)
        press(b"d", "› 37/100 · Fixed loss", "scooter-4-wheel", "d Rule diff", "n Loss")
        press(b"\r", "Approved alternative", "Actual · scooter-4-wheel", "Accepted IDs", "Case ID · Q037")
        press(b"\x1b", "› 37/100 · Fixed loss")
        press(b"a", "› 37/100 · Wrong", "V2 · 49/100")
        press(b"d", "› 42/100 · Lost win")
        press(b"a", "› 42/100 · Still right", "V2 · 51/100")
        press(b"d", "› 37/100 · Fixed loss")
        press(b"\x1b[H", "› 1/100 · Fixed loss")
        press(b"n", "› 6/100 · Lost win", "hook-kit")
        press(b"\x1b[H", "› 1/100 · Fixed loss")
        for i in range(2, 7):
            frame = press(b"j", f"› {i}/100")
        assert all(t in frame for t in ("Crochet case without hooks", "Lost win", "empty-case", "hook-kit")), frame
        H["save"](size[0], "case", frame)
        press(b"\r", "Candidate 2", "Expected · empty-case", "Actual · hook-kit", "Also accepted", "Case ID · Q006")
        press(b"\x1b", "Accepted IDs", "› 6/100 · Lost win")
        saved = view.read_bytes()
    assert json.loads(saved)["candidate"] == chosen
    with open_sets(profile, size) as (_, press):
        press(b"\r", "V2 · 51/100", "Accepted IDs", "› 6/100 · Lost win", "Pinned #2", "hook-kit")
        assert saved == view.read_bytes()
        press(b"a", "V2 · 49/100", "Target IDs", "› 6/100 · Lost win", "hook-kit")
        for i in (16, 26, 36):
            press(b"\x1b[6~", f"› {i}/100")
        press(b"k", "› 35/100 · New regression", "Blue wavy hair", "braiding-hair", "wig")
        press(b"j", "› 36/100")
        scooter = press(b"j", "› 37/100 · Wrong", "scooter-3-wheel", "scooter-4-wheel")
        recovered = press(b"a", "› 37/100 · Fixed loss", "scooter-3-wheel", "scooter-4-wheel", "V2 · 51/100")
        H["save"](size[0], "scooter-target", scooter)
        H["save"](size[0], "scooter-accepted", recovered)
        for i in range(38, 43):
            frame = press(b"j", f"› {i}/100")
        assert "› 42/100 · Still right" in frame
        press(b"a", "› 42/100 · Lost win", "V2 · 49/100")
        press(b"w", "› 2/100 · Still right", "Viking-Jade-20")
    assert before == {path.name:path.read_bytes() for path in store.iterdir()}
    print("PASS", size, "· 100-case saved replay, 50/100 then 49/100 and 51/100, cases 1, 2, 6, 35, 37 and 42")


if __name__ == "__main__":
    if not (ROOT / errors["checks"]["READER"]).is_file():
        print("SKIP approved IDs · separate local reader not installed")
    else:
        for size in H["SIZES"]:
            with TemporaryDirectory() as directory:
                recount(Path(directory) / "library", size)
                invalidated(Path(directory) / "damage", size)
                resize_grade(Path(directory) / "resize", size)
                if (ROOT / "examples/release-review/replay.py").is_file():
                    demo(Path(directory) / "recording", size)
                else:
                    print("SKIP packaged replay · recorded example not installed")
