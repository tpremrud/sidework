"""Damage disposable evidence, cross two tasks and return after another terminal changes focus."""
from contextlib import contextmanager
import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory

checks = runpy.run_path(str(Path(__file__).with_name("search-checks.py")))
H, ROOT = checks["H"], checks["ROOT"]
terminal, controls = H["terminal"], H["controls"]
cli, make_run, candidate = (checks[key] for key in ("cli", "make_run", "candidate"))
PICKS = dict(safe="oak", lamp="lamp-blue", mug="plain", pen="black")
SECOND = dict(PICKS, mug="stripe")


@contextmanager
def open_sets(profile, size):
    with terminal(ROOT, profile, *size) as fd:
        see, press = controls(fd, *size)
        checks["choose"](see, press)
        yield see, press


def blocked(frame):
    assert "Checks unavailable" in frame and "r Retry" in frame, frame
    assert not any(word in frame for word in ("match this set", "Pinned", "PRIVATE", "lamp-blue", "Lost win")), frame


def damaged(profile, size):
    run = make_run(profile)
    first = candidate(profile, run, PICKS)
    rows = profile / "search-checks" / run
    state = profile / "search-checks-view" / run / "review.json"
    with open_sets(profile, size) as (see, press):
        press(b"\r", "› 2/4 · Lost", "c Candidate 1")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #3")
        press(b"c", "V1 · 3/4", "Pinned #3 · Lost win")
        saved = state.read_bytes()
        assert not any(word in saved for word in (b"Catalog", b"striped", b"mug", b"lamp-blue"))
        for file in (rows / "snapshot.json", rows / "candidate-1.json", rows / "candidate-1.pin", state):
            clean = file.read_bytes()
            file.write_bytes(b"PRIVATE BAD DATA")
            blocked(see("Checks unavailable"))
            file.write_bytes(clean)
            press(b"r", "V1 · 3/4", "Pinned #3 · Lost win")
            assert state.read_bytes() == saved
        press(b"\t", "Reading list")
        (rows / "candidate-1.json").unlink()
        blocked(press(b"\t", "Checks unavailable"))
        assert candidate(profile, run, PICKS) == first
        press(b"r", "V1 · 3/4", "Pinned #3 · Lost win")
        candidate(profile, run, SECOND, 2)
        press(b"r", "V2 available", "V1 · 3/4")
        prior = state.read_bytes()
        press(b"\x1b", "› My search checks")
    # Losing both version files must not make the previous v1 appear current, even on a cold start.
    slot = {path:path.read_bytes() for path in (rows / "candidate-2.json", rows / "candidate-2.pin")}
    for path in slot:
        path.unlink()
    with open_sets(profile, size) as (_, press):
        blocked(press(b"\r", "Checks unavailable"))
        candidate(profile, run, dict(SECOND, safe="changed"), 2)
        blocked(press(b"r", "Checks unavailable"))
        assert state.read_bytes() == prior
        for path, body in slot.items():
            path.write_bytes(body)
        press(b"r", "V2 available", "V1 · 3/4", "Pinned #3 · Lost win")
        press(b"c", "V2 · 4/4", "Pinned #3 · Still right")
    print("PASS", size, "· damaged snapshot, view and candidate, missing body, double deletion and replacement")


def crossed(profile, size):
    a = make_run(profile, "Garden A")
    b = make_run(profile, "Garden B")
    assert a != b
    export = cli(profile, "export", a)
    wrong = {"schema":"sidework.search-checks.reply.v1", "assignment_sha256":export["assignment_sha256"],
             "results":[{"id":"mug", "actual":"stripe"}]}
    path = profile.parent / "wrong.json"
    path.write_text(json.dumps(wrong))
    cli(profile, "check", b, path, ok=False)
    assert not cli(profile, "show", b)["candidates"]
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› Garden A", "Garden B")
        press(b"\r", "2/4 match this set", "Garden A")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #3")
        press(b"m", "› Garden A")
        press(b"j", "› Garden B")
        second = press(b"\r", "Garden B", "› 2/4 · Lost")
        assert "Candidate" not in second and "Pinned" not in second, second
        press(b"m", "› Garden B")
        press(b"k", "› Garden A")
        press(b"\r", "Garden A", "Pinned #3", "striped mug")
    print("PASS", size, "· same rows in distinct sets, crossed assignment rejected, pin scoped to original")


def view_loss(profile, size):
    run = make_run(profile)
    candidate(profile, run, PICKS)
    state = profile / "search-checks-view" / run / "review.json"
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 2/4 · Lost")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #3")
        press(b"c", "V1 · 3/4", "Pinned #3 · Lost win")
    original = state.read_bytes()
    state.unlink()
    with open_sets(profile, size) as (_, press):
        blocked(press(b"\r", "Checks unavailable"))
        blocked(press(b"r", "Checks unavailable", "Retry 1 failed"))
        blocked(press(b"r", "Checks unavailable", "Retry 2 failed"))
        assert not state.exists()
        state.write_bytes(original)
        press(b"r", "V1 · 3/4", "Pinned #3 · Lost win")
        assert state.read_bytes() == original
    print("PASS", size, "· removed decision never becomes a new blank review")


def long_ids(profile, size):
    prefix = "compatible-item-long-"
    tail = "-right-side-twin-model-finish-v1"
    one, two = prefix + "a" + tail, prefix + "b" + tail
    run = make_run(profile, rows=[("tool", "replacement part", one, one, two)])
    candidate(profile, run, {"tool":one})
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 1/1 · Lost")
        marked = press(b"c", "V1 · 1/1", "Fixed loss")
        lines = {line.split()[0]:line.split()[1] for line in marked.splitlines()
                 if line.strip().startswith(("Expected ", "After ", "Actual "))}
        assert lines["Expected"] == lines["Actual"] != lines["After"], marked
        assert "-a-" in lines["Expected"] and "-b-" in lines["After"], marked
    print("PASS", size, "· distinguish product IDs even if their ends are identical")


def second_window(profile, size):
    run = make_run(profile)
    candidate(profile, run, PICKS)
    candidate(profile, run, SECOND, 2)
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 2/4 · Lost")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #3")
        press(b"c", "V1 · 3/4")
        press(b"\r", "Case ID · mug", "Candidate 1")
        press(b"\t", "Reading list")
        with open_sets(profile, size) as (_, other):
            other(b"\r", "Pinned #3", "› 3/4 · Lost win")
            other(b"k", "› 2/4 · Fixed loss")
            other(b"c", "V2 · 4/4")
        returned = press(b"\t", "Selection changed", "r Refresh")
        assert "blue desk lamp" not in returned and "match this set" not in returned, returned
        press(b"r", "V2 · 4/4", "blue desk lamp", "Enter inspect", "Pinned #3")
        press(b"\r", "Case ID · lamp", "Candidate 2")
        press(b"\t", "Reading list")
        press(b"\t", "Case ID · lamp")
    print("PASS", size, "· return to a changed selection reorients, unchanged inspection stays put")


def replacement(profile, size):
    a = make_run(profile)
    candidate(profile, a, PICKS)
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 2/4 · Lost")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #3")
        press(b"c", "V1 · 3/4")
    b = make_run(profile, rows=checks["SAMPLE"][:-1])
    folder = profile / "search-checks" / a
    moved = profile.parent / "original"
    folder.rename(moved)
    with open_sets(profile, size) as (_, press):
        visible = press(b"\r", "Unavailable", a[:8], b[:8])
        assert "match this set" not in visible and "No pinned win" not in visible
        press(b"j", "› Unavailable", a[:8])
        blocked(press(b"\r", "Checks unavailable"))
        moved.rename(folder)
        press(b"r", "V1 · 3/4", "Pinned #3", "striped mug")
    print("PASS", size, "· same-name survivor cannot impersonate a removed set after restart")


def lost_directory(profile, size):
    run = make_run(profile)
    candidate(profile, run, PICKS)
    folder = profile / "search-checks-view" / run
    moved = profile.parent / "displaced"
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 2/4 · Lost")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #3")
        press(b"c", "V1 · 3/4", "Pinned #3 · Lost win")
    saved = (folder / "review.json").read_bytes()
    folder.rename(moved)
    with open_sets(profile, size) as (_, press):
        blocked(press(b"\r", "Checks unavailable"))
        assert not folder.exists()
        moved.rename(folder)
        press(b"r", "V1 · 3/4", "Pinned #3 · Lost win")
        assert (folder / "review.json").read_bytes() == saved
    print("PASS", size, "· a displaced decision directory cannot reset the pin on a cold return")


def new_version(profile, size):
    run = make_run(profile)
    candidate(profile, run, PICKS)
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 2/4 · Lost")
        press(b"c", "V1 · 3/4")
        press(b"\r", "Case ID · lamp", "Candidate 1")
        press(b"\t", "Reading list")
        candidate(profile, run, SECOND, 2)
        with open_sets(profile, size) as (_, other):
            other(b"\r", "V1 · 3/4", "V2 available")
        press(b"\t", "Case ID · lamp", "Candidate 1")
        press(b"\x1b", "V1 · 3/4", "V2 available", "c Candidate 2")
    print("PASS", size, "· observing a newer version in a second window keeps the exact older detail")


def hidden_resize(profile, size):
    run = make_run(profile)
    candidate(profile, run, PICKS)
    candidate(profile, run, SECOND, 2)
    with terminal(ROOT, profile, *size, with_resize=True) as (fd, resize):
        see, press = controls(fd, *size)
        checks["choose"](see, press)
        press(b"\r", "› 2/4 · Lost")
        press(b"c", "V1 · 3/4")
        press(b"\r", "Case ID · lamp", "Candidate 1")
        resize(33, 17)
        controls(fd, 33, 17)[0]("Enlarge pane to 34×18")
        with open_sets(profile, size) as (_, other):
            other(b"\r", "V1 · 3/4")
            other(b"j", "› 3/4 · Lost win")
            other(b"c", "V2 · 4/4")
        resize(*size)
        frame = see("Selection changed", "r Refresh")
        assert "Candidate 2" not in frame and "match this set" not in frame, frame
        press(b"r", "V2 · 4/4", "› 3/4 · Still right")
        press(b"\r", "Case ID · mug", "Candidate 2")
        resize(33, 17)
        controls(fd, 33, 17)[0]("Enlarge pane to 34×18")
        resize(*size)
        see("Case ID · mug", "Candidate 2")
    print("PASS", size, "· resize keeps the same case and withholds a concurrently changed version")


def rankers(profile, size):
    sample = ROOT / "examples/search-checks"
    run = cli(profile, "import", sample / "golden.jsonl", "--name", "Catalog sample")["run_id"]
    task = profile.parent / "task.json"
    task.write_text(json.dumps(cli(profile, "export", run)))
    reply = profile.parent / "reply.json"
    for version, ranker in enumerate(("rollback", "title"), start=1):
        process = subprocess.run([sys.executable, "-IB", sample / "rank_catalog.py", task, "--ranker", ranker],
                                 cwd=ROOT, check=True, capture_output=True, timeout=8)
        reply.write_bytes(process.stdout)
        cli(profile, "check", run, reply, "--version", str(version))
    task.unlink()
    reply.unlink()
    store = profile / "search-checks" / run
    before = {file.name:file.read_bytes() for file in store.iterdir()}
    with open_sets(profile, size) as (_, press):
        press(b"\r", "› 1/5 · Lost", "2/5 match this set")
        press(b"w", "p Pin win")
        press(b"p", "Pinned #2")
        v1 = press(b"c", "V1 · 3/5", "Losses fixed 2", "Wins lost 1", "Pinned #2 · Lost win")
        v2 = press(b"c", "V2 · 2/5", "Incomplete · 4 of 5", "New losses 1", "Pinned #2 · Lost win")
        H["save"](size[0], "rollback", v1)
        H["save"](size[0], "title", v2)
        press(b"j", "› 3/5 · New regression", "chair-oak", "chair-metal")
    with open_sets(profile, size) as (_, press):
        press(b"\r", "V2 · 2/5", "› 3/5 · New regression", "Pinned #2 · Lost win")
        press(b"\x1b[F", "› 5/5 · Missing", "— Missing")
        press(b"w", "› 2/5 · Lost win", "steel kettle")
        press(b"\r", "Expected · kettle-steel", "Actual · kettle-glass")
    assert before == {file.name:file.read_bytes() for file in store.iterdir()}
    print("PASS", size, "· local rollback and title rankers, deleted sources, cold pinned miss, unchanged evidence")


if __name__ == "__main__":
    if not (ROOT / checks["READER"]).is_file():
        print("SKIP personal evidence · separate local reader not installed")
    else:
        for size in H["SIZES"]:
            for check in (rankers, hidden_resize, long_ids, view_loss, second_window, damaged, crossed,
                          lost_directory, new_version, replacement):
                with TemporaryDirectory() as directory:
                    check(Path(directory) / "library", size)
