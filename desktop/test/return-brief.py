"""Keep one task and its evidence selected through competing completions."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
helpers = runpy.run_path(str(ROOT / "desktop/test/snake-card.py"))


def fixture(app, library):
    app.mkdir()
    helpers["stage_app"](app)
    (app / "desktop/receipts").symlink_to(ROOT / "desktop/receipts")
    runtime = app / "runtime/sidework.py"
    runtime.unlink()
    runtime.write_text("""
from pathlib import Path
import json, os, sys
data = Path(os.environ['SIDEWORK_DATA_DIR'])
runs = json.loads((data / 'runs.json').read_text())
with (data / 'calls').open('a') as log:
    print(' '.join(sys.argv[1:]), file=log)
if sys.argv[1:] == ['runs','--metadata-only']:
    print(json.dumps([{**r, 'result': None, 'events': []} if isinstance(r, dict) else r for r in runs]))
else:
    assert sys.argv[1] == 'show'
    reply = data / 'reply.json'
    print(reply.read_text() if reply.exists() else json.dumps(next(r for r in runs if r['id'] == sys.argv[2])))
""")
    links = library / "session-links"
    links.mkdir(parents=True)
    binding = dict(project="Garden", cwd=str(app), label=("release-candidate " * 11).strip(),
                   link="codex 00000000-0000-0000-0000-000000000000")
    (links / (hashlib.sha256(b"Garden").hexdigest() + ".json")).write_text(json.dumps(binding))
    rows = []
    for index, (task, status) in enumerate([
        ("Round trip", "ready"), ("Line count", "ready"), ("Parser", "ready"),
        ("Sort order", "ready"), ("Cold start", "ready"), ("Cache hit", "ready"),
        ("Wall contact", "ready"), ("Saved receipt", "invalid"),
        ("Sources", "incomplete"), ("Photo export", "failed"),
    ], 1):
        rows.append(dict(id=f"run-{index}", sequence=index, project="Garden", task=task,
                         kind="check", backend="local", status=status, attempt=1,
                         finished_at=f"2026-12-12T07:{index:02}:00Z", snapshot="a"*64,
                         files=["board.py"], events=[], result="Wall collision passed" if index == 7 else "Complete"))
    rows[-1].update(result=None, error="Image unavailable")
    rows[-2].update(result=None, error="1 of 2 sources checked")
    rows[-3].update(result=None, error="Evidence changed")
    (library / "runs.json").write_text(json.dumps(rows))


def publish(library):
    rows = json.loads((library / "runs.json").read_text())
    rows.append(dict(rows[6], id="next-wall", sequence=11, result="New wall result",
                     finished_at="2026-12-12T07:11:00Z"))
    rows.append(dict(rows[-2], task="Backup", id="another-failure", sequence=12,
                     finished_at="2026-12-12T07:12:00Z"))
    new = library / "update"
    new.write_text(json.dumps(rows))
    new.replace(library / "runs.json")


def check(home, width, height):
    app, library = home / "app", home / "library"
    fixture(app, library)
    calls = library / "calls"
    with helpers["terminal"](app, library, width, height) as fd:
        def see(*words):
            return helpers["read_frame"](fd, width, height, lambda f: all(w in " ".join(f.split()) for w in words))

        def press(key, *words):
            os.write(fd, key)
            return see(*words)

        see("10 new project results", "› Photo export", "Image unavailable", "Enter View details")
        press(b"j", "› Sources", "1 of 2 sources checked", "Local")
        press(b"j", "› Saved receipt", "Evidence changed")
        press(b"j", "› Wall contact", "Wall collision passed")
        detail = press(b"\r", "release-candidate", "l run history", "Wall collision passed")
        assert "Wall collision passed" in " ".join(detail.split()), detail
        publish(library)
        before = calls.read_text().count("runs ")
        end = time.monotonic() + 9
        while calls.read_text().count("runs ") <= before:
            assert time.monotonic() < end
            time.sleep(.05)
        assert "show next-wall" not in calls.read_text()
        press(b"l", "Run run-7", "Wall collision passed")
        press(b"\x1b", "Wall collision passed", "l run history")
        press(b"\x1b", "› Wall contact", "New wall result", "Enter View result")
        press(b"\r", "New wall result", "release-candidate")
        press(b"l", "Run next-wall")
        assert "show another-failure" not in calls.read_text()
        print(f"PASS {width}×{height} · same task, pinned and refreshed artifacts")


def distinguish(home, width, height, by_project):
    app, library = home / "app", home / "library"
    fixture(app, library)
    path = library / "runs.json"
    failed = json.loads(path.read_text())[-1]
    rows = []
    for index, suffix in enumerate([*map(str, range(1, 10)), "ten", "eleven"], 1):
        project = "Garden " + suffix if by_project else "Garden"
        task = "Export" if by_project else "Verify photo export for release candidate " + suffix
        rows.append(dict(failed, id="failed-" + suffix, sequence=index, project=project,
                         task=task, backend="archil"))
    path.write_text(json.dumps(rows))
    with helpers["terminal"](app, library, width, height) as fd:
        def see(*parts):
            return helpers["read_frame"](fd, width, height, lambda f: all(p in f for p in parts))

        see("11 new project results")
        os.write(fd, b"j")
        old = see("› ", "Image unavailable")
        assert "ten" in old and "failed" in old, old
        os.write(fd, b"\t")
        see("Reading list")
        for seq, target in enumerate(rows[-2:], 12):
            rows.append(dict(target, id=target["id"].replace("failed", "updated"),
                             sequence=seq, status="ready", error=None, result="Converted",
                             finished_at="2026-12-12T07:12:00Z"))
        path.write_text(json.dumps(rows))
        os.write(fd, b"\t")
        refreshed = see("Converted", "Enter View result")
        assert "ten" in refreshed and "recovered" in refreshed and "Archil" in refreshed, refreshed
        os.write(fd, b"\r")
        detail = see("Converted", "Files checked")
        identity = rows[-2]["project" if by_project else "task"]
        assert identity in " ".join(detail.split()) and "recovered" in detail, detail
        os.write(fd, b"l")
        history = see("Run updated-ten")
        assert "ten" in history and "recovered" in history, history
        print(f"PASS {width}×{height} · 11 results, distinct {'projects' if by_project else 'tasks'}")


def similar_regions(home, width, height):
    app, library = home / "app", home / "library"
    fixture(app, library)
    path = library / "runs.json"
    run = json.loads(path.read_text())[6]
    projects = ["photo-processing-east-production-v2", "photo-processing-west-production-v2"]
    path.write_text(json.dumps([dict(run, project=name, task="Export", id=f"export-{i}",
                                     sequence=i, result="Converted", backend="archil")
                                for i, name in enumerate(projects)]))
    with helpers["terminal"](app, library, width, height) as fd:
        def see(marker, project):
            screen = helpers["read_frame"](fd, width, height, lambda f: marker in f and "Converted" in f)
            selected = screen.split("› ", 1)[-1].split("• ", 1)[0]
            assert project in "".join(selected.split()), screen

        see("› Export", projects[1])
        os.write(fd, b"j")
        see("› Export", projects[0])
        os.write(fd, b"\r")
        see("Files checked", projects[0])
        os.write(fd, b"l")
        see("Run export-0", projects[0])
        print(f"PASS {width}×{height} · project region remains readable")


def partial_evidence(home, width, height):
    app, library = home / "app", home / "library"
    fixture(app, library)
    path = library / "runs.json"
    row = json.loads(path.read_text())[8]
    path.write_text(json.dumps([dict(row, checked=1, total=2, error=None, result="River gauge at 12 m")]))
    with helpers["terminal"](app, library, width, height) as fd:
        see, press = helpers["controls"](fd, width, height)
        see("Incomplete", "1 of 2 sources checked")
        detail = press(b"\r", "Incomplete", "Files checked", "River gauge")
        assert "1 of 2 sources checked" in detail and "River gauge at 12 m" in detail, detail
        assert detail.index("Incomplete") < detail.index("River gauge") < detail.index("Files checked")
        print(f"PASS {width}×{height} · incomplete coverage and finished evidence")


def wrong_reply(home, width, height, field):
    app, library = home / "app", home / "library"
    fixture(app, library)
    path = library / "runs.json"
    row = dict(json.loads(path.read_text())[6], root=str(app), artifact="good.artifact")
    event = dict(at=row["finished_at"], phase="ready", detail="PRIVATE_EVENT", attempt=1)
    other = dict(row, result="PRIVATE_RESULT", events=[event])
    other[field] = ["PRIVATE_FILE"] if field == "files" else "other"
    (library / "reply.json").write_text(json.dumps(other))
    path.write_text(json.dumps([row]))
    with helpers["terminal"](app, library, width, height) as fd:
        see, press = helpers["controls"](fd, width, height)
        summary = helpers["read_frame"](fd, width, height,
            lambda f: "PRIVATE" in f or "evidence is unavailable" in " ".join(f.split()))
        assert "PRIVATE" not in summary and "Wall contact" in summary, summary
        detail = press(b"\r", "Files checked", "board.py")
        history = press(b"l", "History unavailable", "Run run-7")
        assert "PRIVATE" not in detail + history
        press(b"\x1b", "Files checked")
        print(f"PASS {width}×{height} · rejected mismatched {field} in a saved reply")


def damaged_runs(home, width, height):
    app, library = home / "app", home / "library"
    fixture(app, library)
    path = library / "runs.json"
    row = json.loads(path.read_text())[6]
    path.write_text(json.dumps([row]))
    with helpers["terminal"](app, library, width, height) as fd:
        see, press = helpers["controls"](fd, width, height)
        see("› Wall contact", "Wall collision passed")
        malformed = dict(row, id="broken", task={"toString": None}, error="PRIVATE_RUN")
        bad_event = dict(at="2026-12-12T07:12:00Z", phase="PRIVATE_EVENT", detail={}, attempt=1)
        update = library / "update"
        bad_status = dict(row, sequence=9, id="other", task="Sort", status="PRIVATE_STATUS", error="PRIVATE_ERROR")
        update.write_text(json.dumps([dict(row, events=[None, bad_event]), bad_status, malformed, None]))
        update.replace(path)
        summary = see("Unreadable checks skipped", "› Wall contact")
        assert "PRIVATE" not in summary
        history = press(b"l", "Invalid event", "Run run-7")
        assert "PRIVATE" not in history
        press(b"\x1b", "› Wall contact")
        print(f"PASS {width}×{height} · damaged rows and invalid events after refresh")


def damaged_chat(home, width, height):
    app, library = home / "app", home / "library"
    fixture(app, library)
    path = library / "runs.json"
    row = json.loads(path.read_text())[6]
    answer = "北" * 15 + "合格"
    path.write_text(json.dumps([dict(row, root=str(app), result=answer)]))
    next((library / "session-links").glob("*.json")).write_text("PRIVATE_LINK")
    with helpers["terminal"](app, library, width, height) as fd:
        see, press = helpers["controls"](fd, width, height)
        see("› Wall contact", "北", "Enter View result")
        detail = press(b"\r", "北", "Chat link invalid", "l run history", "g relink")
        assert answer in "".join(detail.split()) and "PRIVATE" not in detail, detail
        press(b"l", "Run history")
        print(f"PASS {width}×{height} · damaged chat leaves room for a wide verdict")


def wide_answer(home, width, height, answer):
    app, library = home / "app", home / "library"
    fixture(app, library)
    path = library / "runs.json"
    row = json.loads(path.read_text())[6]
    path.write_text(json.dumps([dict(row, result=answer)]))
    with helpers["terminal"](app, library, width, height) as fd:
        see, press = helpers["controls"](fd, width, height)
        summary = see(answer[0], "Enter View result")
        assert "› Wall contact" in summary and answer in "".join(summary.split()), summary
        detail = press(b"\r", answer[0], "l run history")
        assert answer in "".join(detail.split()), detail
        if height >= 18:
            assert "release-candidate" in detail, detail
        print(f"PASS {width}×{height} · wide result stays complete beside a long chat")


if __name__ == "__main__":
    for size in [(34, 9), (34, 18), (95, 28)]:
        with tempfile.TemporaryDirectory() as directory:
            damaged_chat(Path(directory), *size)
        for answer in ("結果" * 8 + "通過", "👩‍💻" * 12 + "合格"):
            with tempfile.TemporaryDirectory() as directory:
                wide_answer(Path(directory), *size, answer)
    for size in [(34, 18), (95, 28)]:
        with tempfile.TemporaryDirectory() as directory:
            check(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            damaged_runs(Path(directory), *size)
        for field in ("root", "artifact", "source", "files"):
            with tempfile.TemporaryDirectory() as directory:
                wrong_reply(Path(directory), *size, field)
        with tempfile.TemporaryDirectory() as directory:
            partial_evidence(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            similar_regions(Path(directory), *size)
        for by_project in (False, True):
            with tempfile.TemporaryDirectory() as directory:
                distinguish(Path(directory), *size, by_project)
