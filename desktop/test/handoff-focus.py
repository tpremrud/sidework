"""Check handoff actions against the project visible before a competing refresh."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import time

history = runpy.run_path(str(Path(__file__).with_name("history.py")))
helpers = history["first"]["HELPERS"]


def evidence_fixture(home):
    app, library, _ = history["fixture"](home, False)
    (app / "runtime").unlink()
    (app / "runtime").mkdir()
    (app / "runtime/sidework.py").write_text("""
import json, os, sys
from pathlib import Path
rows = [dict(id=key, kind="check", project="Garden", task="Check " + key, sequence=index,
             status="ready", attempt=1, artifact="accepted.txt")
        for index, key in enumerate(["other", "damaged", "good"], 1)]
if sys.argv[1] == "runs":
    bad = dict(rows[0], id="bad", status="PRIVATE_STATUS", error="PRIVATE_ERROR")
    print(json.dumps([bad, *rows]))
elif sys.argv[1] == "projects":
    print(json.dumps([dict(name="Garden", config=dict(backend="unrecognized"), config_digest="a"*64)]))
elif sys.argv[1] in ("run", "sync"):
    (Path(os.environ["SIDEWORK_DATA_DIR"]) / "unexpected").touch()
    print(json.dumps({"id":"unexpected"}))
else:
    assert sys.argv[1] == "show"
    row = next(item for item in rows if item["id"] == sys.argv[2])
    if row["id"] == "other":
        row.update(artifact="unrelated.txt", result="PRIVATE_OUTCOME")
    elif row["id"] == "damaged" or (Path(os.environ["SIDEWORK_DATA_DIR"]) / "damaged").exists():
        row.update(status="invalid", error="Cannot verify accepted result: PRIVATE_PATH")
    else:
        row.update(result="All checks passed")
    print(json.dumps(row))
""")
    return app, library


def evidence(home, width, height):
    app, library = evidence_fixture(home)
    with helpers["terminal"](app, library, width, height) as fd:
        see, press = helpers["controls"](fd, width, height)
        see("› Garden")
        os.write(fd, b"h")
        first = helpers["read_frame"](fd, width, height,
            lambda f: "Project handoffs" in f and ("PRIVATE" in f or "unavailable" in f))
        assert "PRIVATE" not in first and "Check other" in first, first
        assert "s sync" not in first and "r run" not in first
        os.write(fd, b"r")
        time.sleep(.1)
        os.write(fd, b"s")
        time.sleep(.1)
        invalid = press(b"\x1b[B", "Check damaged", "invalid", "verified")
        good = press(b"\x1b[B", "Check good", "All checks passed")
        assert "PRIVATE" not in invalid + good
        assert not (library / "unexpected").exists()
        # Metadata stays ready. Only reopening the saved bytes can change the verdict.
        for damaged in (True, False):
            press(b"i", "Import existing work")
            marker = library / "damaged"
            if damaged:
                marker.touch()
            else:
                marker.unlink()
            os.write(fd, b"\x1b")
            screen = helpers["read_frame"](fd, width, height,
                lambda f: "Check good" in f and ("All checks passed" in f or "verified" in f))
            verdict = "The saved result could not be verified." if damaged else "All checks passed"
            status = "invalid" if damaged else "ready"
            assert f"3/3 Garden {status} Check good {verdict}" in " ".join(screen.split()), screen
            assert ("All checks passed" in screen) != damaged and "PRIVATE" not in screen, screen
        press(b"\x1b", "› Garden")
        print(f"PASS {width}×{height} · handoffs withhold unrelated evidence and raw verification errors")


def check(home, width, height):
    app, library, _ = history["fixture"](home, False)
    (app / "runtime").unlink()
    (app / "runtime").mkdir()
    (app / "runtime/sidework.py").write_text("""
import json, os, sys
from pathlib import Path
data = Path(os.environ["SIDEWORK_DATA_DIR"])
state = json.loads((data / "state").read_text())
action = sys.argv[1]
if action in ("runs", "projects"):
    print(json.dumps(state[action]))
elif action == "show":
    print(json.dumps(next(row for row in state["runs"] if row["id"] == sys.argv[2])))
else:
    assert action in ("run", "sync")
    target = next(project for project in state["projects"] if project["name"] == sys.argv[2])
    if sys.argv[3:] != ["--expect-config", target["config_digest"]]:
        print(json.dumps({"error": "Project settings changed."}), file=sys.stderr)
        sys.exit(1)
    with (data / "calls").open("a") as log:
        print(action, sys.argv[2], file=log)
    print(json.dumps({"id":action + "-receipt"}))
""")
    calls = library / "calls"
    calls.touch()

    def publish(names, backend="local"):
        token = ("a" if backend == "archil" else "b") * 64
        projects = [dict(name=name, config=dict(backend=backend), config_digest=token) for name in names]
        runs = [dict(project=name, id=name.lower(), kind="check", sequence=i,
                     task=name + " check", status="ready", result=name + " passed", attempt=1)
                for i, name in enumerate(names, 1)]
        update = library / "update"
        update.write_text(json.dumps(dict(projects=projects, runs=runs)))
        update.replace(library / "state")

    publish(["Garden", "Pond"])
    with helpers["terminal"](app, library, width, height) as fd:
        see, press = helpers["controls"](fd, width, height)
        see("› Garden")
        press(b"h", "Project: Garden", "Garden passed")
        press(b"p", "Project: Pond")
        press(b"\x1b[B", "Pond passed")
        publish(["Arbor", "Garden", "Pond"])
        after = see("/3")
        assert "Project: Pond" in after and "Pond check" in after, after
        if "Pond passed" not in after:
            after = see("/3", "Pond passed")
        press(b"r", "Submitted run-receipt")
        press(b"s", "Submitted sync-receipt")
        expected = ["run Pond", "sync Pond"]
        assert calls.read_text().splitlines() == expected, calls.read_text()
        assert "Project: Pond" in after and "Pond passed" in after, after

        publish(["Arbor", "Garden"])
        see("Project unavailable", "Run unavailable")
        publish(["Arbor", "Garden", "Pond"])
        see("3 projects", "Project unavailable", "Run unavailable")
        for key in (b"r", b"s"):
            os.write(fd, key)
            time.sleep(.15)
        assert calls.read_text().splitlines() == expected
        press(b"p", "Project: Arbor")
        press(b"\x1b[B" + b"\x1b[114u", "Arbor passed")
        assert calls.read_text().splitlines() == expected
        # A name can be reused with a different worker before the next timer tick.
        publish(["Arbor", "Garden", "Pond"], backend="archil")
        press(b"r", "Project unavailable", "Project settings changed")
        assert calls.read_text().splitlines() == expected
        press(b"p", "Project: Arbor", "Archil")
        press(b"s", "Submitted sync-receipt")
        assert calls.read_text().splitlines() == expected + ["sync Arbor"]
        press(b"\x1b", "› Garden")
        print(f"PASS {width}×{height} · retained targets, removed rows and changed worker")


if __name__ == "__main__":
    for size in ((34, 18), (95, 28)):
        with tempfile.TemporaryDirectory() as directory:
            check(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            evidence(Path(directory), *size)
