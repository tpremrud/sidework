"""Drive real Projects input with disposable app, browser, Rex and preview handlers."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import select
import shutil
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
first = runpy.run_path(str(ROOT / "desktop/test/first-minute.py"))
terminal = first["HELPERS"]["terminal"]
read_frame = first["HELPERS"]["read_frame"]


def fixture(home, legacy):
    app, library, tools = home / "app", home / "library", home / "bin"
    first["copy_app"](app)
    (app / "apps").unlink()
    (app / "apps").mkdir()
    shutil.copyfile(ROOT / "apps/registry.mjs", app / "apps/registry.mjs")
    (app / "apps/archil.mjs").write_text("""
import {appendFile, access} from 'node:fs/promises';
import {join} from 'node:path';
const file = name => join(process.env.SIDEWORK_DATA_DIR, name);
const action = process.argv[2];
await appendFile(file('calls'), (action === 'stop' && process.argv.length !== 4 ? 'bad stop' : action)+'\\n');
if (action === 'open') {
  await appendFile(file('versions'), (process.argv[4] || 'missing')+'\\n');
  for (let i=0; i<200; i++) {
    try {await access(file('wait'));} catch {break;}
    await new Promise(resolve => setTimeout(resolve, 20));
  }
  process.send({type:'preview-ready',url:'http://127.0.0.1:4567/'});
}
""")
    (app / "desktop/open-original.mjs").write_text("""
import {appendFile} from 'node:fs/promises';
import {join} from 'node:path';
export function openOriginal() {
  return appendFile(join(process.env.SIDEWORK_DATA_DIR, 'calls'), 'browser\\n');
}
""")
    tools.mkdir()
    for name in ("rex", "codex", "preview"):
        program = tools / name
        program.write_text('#!/bin/sh\necho "$1" >> "$SIDEWORK_DATA_DIR/calls"\n')
        program.chmod(0o700)

    def digest(text):
        return hashlib.sha256(text.encode()).hexdigest()

    library.mkdir()
    folder = str(home.resolve())
    event = dict(time="2026-12-12T07:05:00.000Z", phase="Started", detail="Fixture ready")
    if legacy:
        project = "Snake"
        (library / "snake-preview.json").write_text(json.dumps(
            dict(project=project, status="Stopped", root=folder, events=[event])))
    else:
        app_id = digest(folder)
        project = "app-" + app_id
        registry = library / "apps" / app_id
        registry.mkdir(parents=True)
        (registry / "app.json").write_text(json.dumps(
            dict(name="Garden", root=folder, id=app_id, version="a" * 64)))
        (registry / "state.json").write_text(json.dumps(dict(status="running", events=[event])))
    links = library / "session-links"
    links.mkdir()
    binding = links / (digest(project) + ".json")
    binding.write_text(json.dumps(dict(project=project, cwd=folder, label="Release notes",
                                       link="codex 00000000-0000-0000-0000-000000000000")))
    return app, library, binding


def check(home, legacy, width, height):
    app, library, _ = fixture(home, legacy)
    calls = library / "calls"
    calls.touch()
    tools = home / "bin"
    title = "› Snake game" if legacy else "› Garden"
    with patch.dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"],
                    REX_BLOCK="fixture", SNAKE_PREVIEW_LAUNCHER=str(tools / "preview")), \
            terminal(app, library, width, height) as fd:
        see, press = first["HELPERS"]["controls"](fd, width, height)

        def history(origin):
            screen = press(b"l", "Run history", "Fixture ready")
            assert "open linked" not in screen and "play Snake" not in screen
            time.sleep(.2)
            before = calls.read_text()
            for key in (b"\r", b"g", b"p", b"s"):
                os.write(fd, key)
                time.sleep(.25)
                assert calls.read_text() == before, (origin, key, calls.read_text())
            print(f"PASS {width}×{height} {title} from {origin} · Enter g p s passive")

        see(title, "l run history")
        history("list")
        press(b"\x1b", title)
        press(b"\r", "Release notes", "p play" if legacy else "s Stop app")
        if not legacy and "browser" not in calls.read_text():
            see("Opened Garden.")
        history("detail")
        press(b"\x1b", "Release notes")
        press(b"g", "Opened linked chat.")
        os.write(fd, b"p" if legacy else b"s")
        time.sleep(.35)
        expected = ["split", "play"] if legacy else ["open", "browser", "split", "stop"]
        assert calls.read_text().splitlines() == expected, calls.read_text()


def changed_app(home, width, height):
    app, library, _ = fixture(home, False)
    calls = library / "calls"
    wait = library / "wait"
    calls.touch()
    record = next((library / "apps").glob("*/app.json"))
    original = json.loads(record.read_text())
    replacement = dict(original, name="New Garden", version="b"*64)

    def change(value):
        updated = record.with_suffix(".updated")
        updated.write_text(json.dumps(value))
        updated.replace(record)

    def wait_for_call(count):
        deadline = time.monotonic() + 3
        while len(calls.read_text().splitlines()) < count:
            assert time.monotonic() < deadline, calls.read_text()
            time.sleep(.02)

    with terminal(app, library, width, height) as fd:
        see, press = first["HELPERS"]["controls"](fd, width, height)
        see("› Garden", "Enter Open app")
        change(replacement)
        os.write(fd, b"\r")
        time.sleep(.35)
        assert not calls.read_text(), calls.read_text()
        see("App changed", "Esc to choose", "s Stop app")
        press(b"\x1b", "› Selection unavailable")
        change(original)
        see("› Selection unavailable", "  Garden")
        os.write(fd, b"\r")
        time.sleep(.1)
        assert not calls.read_text()
        press(b"j", "› Garden", "Enter Open app")
        wait.touch()
        try:
            press(b"\r", "Opening private preview")
            wait_for_call(1)
            change(replacement)
        finally:
            wait.unlink()
        see("App changed", "Esc to choose", "s Stop app")
        time.sleep(.3)
        assert calls.read_text().splitlines() == ["open"], calls.read_text()
        assert (library / "versions").read_text().splitlines() == [original["version"]]
        # Even restoring the old registration cannot reclaim a departed selection.
        change(original)
        time.sleep(1.2)
        for key in (b"\r", b"g"):
            os.write(fd, key)
            time.sleep(.1)
        assert calls.read_text().splitlines() == ["open"], calls.read_text()
        # Stop still refers to the active resource for the same registered folder.
        press(b"s", "Stopping sandbox")
        wait_for_call(2)
        assert calls.read_text().splitlines() == ["open", "stop"], calls.read_text()
        press(b"\x1b", "› Selection unavailable")
        press(b"j", "› Garden")
        print(f"PASS {width}×{height} · versioned Open, stale reply suppressed and independent Stop")


def long_app_name(home, width, height):
    app, library, binding = fixture(home, False)
    record = next((library / "apps").glob("*/app.json"))
    name = "release candidate " * 11 + "East"
    record.write_text(json.dumps(dict(json.loads(record.read_text()), name=name)))
    binding.write_text(json.dumps(dict(json.loads(binding.read_text()), label="Chat " * 40)))
    with terminal(app, library, width, height) as fd:
        see, press = first["HELPERS"]["controls"](fd, width, height)
        selected = see("Enter Open app")
        assert "East" in selected and "Running" in selected, selected
        opened = press(b"\r", "Opened ", "Chat ", "s Stop app")
        assert "Private preview running" in opened and "l run history" in opened, opened
        press(b"l", "Run history")
        print(f"PASS {width}×{height} · long app name, notice and chat")


def damaged_files(home):
    app, library, binding = fixture(home, False)
    binding.write_text("PRIVATE_CHAT is not JSON")
    state = next((library / "apps").glob("*/state.json"))
    data = json.loads(state.read_text())
    data["events"].extend([None, {"phase": "PRIVATE_EVENT", "detail": {}}])
    state.write_text(json.dumps(data))
    with terminal(app, library, 34, 18) as fd:
        def see(*words):
            screen = read_frame(fd, 34, 18, lambda f: all(word in f for word in words))
            assert "PRIVATE" not in screen, screen

        see("› Garden")
        os.write(fd, b"l")
        see("Run history", "Invalid", "Fixture ready")
        os.write(fd, b"\x1b")
        see("› Garden")
        os.write(fd, b"\r")
        see("Chat link invalid", "g relink")
        os.write(fd, b"l")
        see("Run history", "Invalid")
        os.write(fd, b"\x1b")
        see("g relink")
        os.write(fd, b"\x1b")
        see("› Garden")


def damaged_events(home, width, height):
    app, library, _ = fixture(home, False)
    state = next((library / "apps").glob("*/state.json"))
    data = json.loads(state.read_text())
    event = data["events"][0]
    data["events"] = [event] * 15 + [
        None, dict(event, phase="Saved file restored", detail="PRIVATE_RESTORE"),
        dict(event, phase="Private preview opened", detail="End of log"),
    ]
    state.write_text(json.dumps(data))
    with terminal(app, library, width, height) as fd:
        def see(word):
            frame = read_frame(fd, width, height, lambda f: word in f)
            assert not any(text in frame for text in (
                "Saved file restored", "PRIVATE_RESTORE", "Same save", "No sandbox events")), frame
            return frame

        see("› Garden")
        os.write(fd, b"l")
        see("Invalid event")
        os.write(fd, b"\x1b[F")
        bottom = see("End of log")
        assert "Restore not verified · 07:05:00 UTC" in " ".join(bottom.split()), bottom
        os.write(fd, b"\x1b[H")
        see("Invalid event")
        os.write(fd, b"\x1b")
        see("› Garden")
        state.write_text(json.dumps(dict(data, events=None)))
        os.write(fd, b"l")
        read_frame(fd, width, height, lambda f: "Invalid event" in f and "Fixture ready" not in f
                   and "No sandbox events" not in f)
        print(f"PASS {width}×{height} · damaged and null logs withhold the restore verdict")


def chat_link(home, width, height):
    app, library, binding = fixture(home, True)
    tools, calls = home / "bin", library / "calls"
    calls.touch()
    # A delayed split must not restart on key repeat or update the next screen.
    (tools / "rex").write_text(
        '#!/bin/sh\necho "$1" >> "$SIDEWORK_DATA_DIR/calls"\nsleep .35\n')
    link = json.loads(binding.read_text())
    with patch.dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"],
                    REX_BLOCK="fixture"), terminal(app, library, width, height) as fd:
        def see(text):
            frame = read_frame(fd, width, height, lambda f: text in f)
            assert "PRIVATE" not in frame and "Opened linked" not in frame, frame

        see("› Snake game")
        for bad_folder in (home / "absent", tools):
            binding.write_text(json.dumps(dict(link, cwd=str(bad_folder), label="PRIVATE_CHAT")))
            os.write(fd, b"\r")
            see("g relink")
            os.write(fd, b"g")
            see("m paste a chat link")
            os.write(fd, b"\x1b")
            see("g relink")
            os.write(fd, b"\x1b")
            see("› Snake game")
        binding.write_text(json.dumps(link))
        os.write(fd, b"\r")
        see("Release notes")
        binding.write_text(json.dumps(dict(link, cwd=str(tools))))
        os.write(fd, b"g")
        see("g relink")
        assert "split" not in calls.read_text()
        os.write(fd, b"\x1b")
        see("› Snake game")
        binding.write_text(json.dumps(link))
        os.write(fd, b"\r")
        see("Release notes")
        os.write(fd, b"g")
        time.sleep(.08)
        os.write(fd, b"g")
        os.write(fd, b"\x1b")
        see("› Snake game")
        time.sleep(.6)
        while select.select([fd], [], [], .03)[0]:
            assert b"Opened linked" not in os.read(fd, 65536)
        assert calls.read_text().splitlines().count("split") == 1, calls.read_text()
        print(f"PASS {width}×{height} · relink, stale target and delayed repeat")


def delayed_reentry(home, width, height):
    app, library, _ = fixture(home, True)
    calls, wait = library / "calls", library / "pending"
    calls.touch()
    tools = home / "bin"
    for name in ("rex", "preview"):
        (tools / name).write_text("""#!/bin/sh
echo "$1" >> "$SIDEWORK_DATA_DIR/calls"
n=0
while [ -f "$SIDEWORK_DATA_DIR/pending" ] && [ "$n" -lt 150 ]; do
  sleep .02
  n=$((n+1))
done
echo "$1 done" >> "$SIDEWORK_DATA_DIR/calls"
""")

    def until(line):
        deadline = time.monotonic() + 4
        while line not in calls.read_text().splitlines():
            assert time.monotonic() < deadline, calls.read_text()
            time.sleep(.02)

    with patch.dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"],
                    REX_BLOCK="fixture", SNAKE_PREVIEW_LAUNCHER=str(tools / "preview")), \
            terminal(app, library, width, height) as fd:
        see, press = first["HELPERS"]["controls"](fd, width, height)
        see("› Snake game")
        press(b"\r", "Release notes", "p play")
        for key, action in ((b"g", "split"), (b"p", "play")):
            wait.touch()
            try:
                os.write(fd, key)
                until(action)
                press(b"l", "Run history")
                press(b"\x1b", "Release notes")
                os.write(fd, key)
                time.sleep(.25)
            finally:
                wait.unlink()
            until(action + " done")
            time.sleep(.1)
        assert calls.read_text().splitlines() == ["split", "split done", "play", "play done"], calls.read_text()
        os.write(fd, b"g")
        see("Opened linked chat.")
        os.write(fd, b"p")
        time.sleep(.3)
        for action in ("split", "play"):
            assert calls.read_text().splitlines().count(action) == 2, calls.read_text()
        print(f"PASS {width}×{height} · pending split and play survive a history round trip")


def replaced_preview(home, width, height):
    app, library, _ = fixture(home, True)
    path, calls = library / "snake-preview.json", library / "calls"
    calls.touch()
    original = json.loads(path.read_text())
    other = home / "other"
    other.mkdir()
    replacement = dict(original, root=str(other), status="Playable", url="http://127.0.0.1:4567/")
    with terminal(app, library, width, height) as fd:
        see, press = first["HELPERS"]["controls"](fd, width, height)
        see("› Snake game")
        press(b"\r", "p play Snake", "Release notes")
        path.unlink()
        see("Preview unavailable")
        path.write_text(json.dumps(replacement))
        stale = see("Preview unavailable", "Choose Snake again")
        assert "p play" not in stale and "g link" not in stale
        os.write(fd, b"p")
        time.sleep(.3)
        assert not calls.read_text(), calls.read_text()
        press(b"\x1b", "› Selection unavailable", "Snake game")
        press(b"j", "› Snake game")
        press(b"\r", "p play Snake", "Playable")
        press(b"p", "Opened private Snake preview.")
        assert calls.read_text().splitlines() == ["browser"]
        path.write_text(json.dumps(original))
        see("Preview unavailable")
        os.write(fd, b"p")
        time.sleep(.2)
        assert calls.read_text().splitlines() == ["browser"]
        print(f"PASS {width}×{height} · removed and replaced legacy preview requires reselection")


def grouped_edits(home, width, height):
    app, library, binding = fixture(home, False)
    binding.unlink()
    calls = library / "calls"
    calls.touch()
    registry = app / "apps/registry.mjs"
    registry.rename(registry.with_name("original.mjs"))
    registry.write_text("""
import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
export {getApp, listApps} from './original.mjs';
export async function registerApp(folder) {
  await writeFile(join(process.env.SIDEWORK_DATA_DIR, 'field'), folder);
  throw new Error('Checked folder');
}
""")
    enter, two = b"\x1b[13u", b"\x1b[50u"
    field = library / "field"
    with patch.dict(os.environ, PATH=str(home / "bin") + os.pathsep + os.environ["PATH"]), \
            terminal(app, library, width, height) as fd:
        see, press = first["HELPERS"]["controls"](fd, width, height)
        see("› Garden")
        for jump in (b"\x1b[F", b"\x1b[6~", b"\x1b[H", b"\x1b[5~"):
            os.write(fd, jump + enter)
            time.sleep(.1)
        press(b"a", "Add a prepared app")
        assert not calls.read_text(), calls.read_text()
        press(b"/garden1", "/garden1")
        press(two + enter, "/garden12")
        time.sleep(.2)
        assert not field.exists()
        press(enter, "Checked folder")
        assert field.read_text() == "/garden12"
        press(b"\x1b", "› Garden")
        press(b"h", "Project handoffs")
        press(b"i", "Project name")
        press(b"Garden1", "> Garden1")
        press(two + enter, "> Garden12")
        press(enter, "Existing folder")
        press(b"\x1b", "Project handoffs")
        press(b"\x1b", "› Garden")
        press(b"\r", "Opened Garden.", "g link")
        press(b"g", "m paste")
        press(b"m", "Waiting for a link")
        link = b"codex://threads/00000000-0000-0000-0000-000000000000"
        press(b"\x1b[200~" + link + b"\x1b[201~", "Codex link ready")
        os.write(fd, b"\x7f" + two + enter)
        time.sleep(.25)
        assert not binding.exists()
        press(enter, "Codex chat linked")
        assert json.loads(binding.read_text())["link"] == link[:-1].decode() + "2"
        print(f"PASS {width}×{height} · edit before confirmation in all three forms")


def input_batches(home, width, height):
    app, library, _ = fixture(home, False)
    calls = library / "calls"
    calls.touch()
    enter, escape, stop = b"\x1b[13u", b"\x1b[27u", b"\x1b[115u"
    # Never send handoff shortcuts to a real controller.
    (app / "runtime").unlink()
    (app / "runtime").mkdir()
    (app / "runtime/sidework.py").write_text("""
import json, os, sys
from pathlib import Path
action = sys.argv[1]
if action == "runs":
    print("[]")
elif action == "projects":
    print(json.dumps([{"name":"Garden"}, {"name":"Pond"}]))
else:
    with (Path(os.environ["SIDEWORK_DATA_DIR"]) / "calls").open("a") as log:
        print(action, file=log)
    print(json.dumps({"id":"fixture", "log":"fixture"}))
""")
    with terminal(app, library, width, height, with_resize=True) as (fd, resize):
        see, press = first["HELPERS"]["controls"](fd, width, height)

        def shrink():
            resize(26, 7)
            frame = bytearray()
            deadline = time.monotonic() + 3
            while b"Enlarge pane" not in frame:
                assert time.monotonic() < deadline
                if select.select([fd], [], [], .05)[0]:
                    frame.extend(os.read(fd, 65536))

        see("› Garden")
        press(b"l" + enter, "Run history")
        press(escape + enter, "› Garden")
        press(b"\x1b[B" + enter, "› Snake")
        press(b"k", "› Garden")
        press(b"a" + enter, "Add a prepared app")
        press(escape, "› Garden")
        press(b"a\x1b[113u", "Add a prepared app", "  q")
        press(b"h", "qh")
        press(escape, "› Garden")
        press(b"h" + enter, "Project handoffs", "Project: Garden")
        press(b"p\x1b[114u", "Project: Pond")
        press(b"i", "Import existing work")
        press(b"q", "> q")
        shrink()
        os.write(fd, b"r")
        time.sleep(.1)
        resize(width, height)
        assert "> qr" not in see("> q")
        press(b"h", "> qh")
        press(escape, "Project handoffs")
        shrink()
        os.write(fd, b"s")
        time.sleep(.1)
        resize(width, height)
        see("Project handoffs")
        press(escape + stop, "› Garden")
        assert not calls.read_text(), calls.read_text()

        press(enter, "Opened Garden.", "s Stop app")
        for text in (b"Enter", b"\x1b[13;1:2u", b"\x1b[200~s\x1b[201~"):
            os.write(fd, text)
            time.sleep(.1)
        for following in (enter, stop):
            press(b"l" + following, "Run history")
            press(escape, "s Stop app")
        press(escape + stop, "› Garden")
        time.sleep(.25)
        assert calls.read_text().splitlines() == ["open", "browser"], calls.read_text()
        print(f"PASS {width}×{height} · rapid navigation, typing, resize and launcher counts")


def fast_switch(home):
    app, library, _ = fixture(home, False)
    with terminal(app, library, 34, 18) as fd:
        def see(text):
            return read_frame(fd, 34, 18, lambda frame: text in frame)

        see("› Garden")
        for following in (b"\x1b[B", b"\x1b[13u"):
            os.write(fd, b"\t" + following)
            see("Reading list")
            os.write(fd, b"\t")
            see("› Garden")
        assert not (library / "calls").exists()


def overlapping_apps(home, width, height):
    app, library, _ = fixture(home, False)
    calls = library / "calls"
    wait = library / "wait"
    wait.touch()
    pond = home / "Pond"
    pond.mkdir()
    app_id = hashlib.sha256(str(pond.resolve()).encode()).hexdigest()
    registry = library / "apps" / app_id
    registry.mkdir()
    (registry / "app.json").write_text(json.dumps(
        dict(name="Pond", root=str(pond.resolve()), id=app_id, version="b" * 64)))
    with terminal(app, library, width, height) as fd:
        see, press = first["HELPERS"]["controls"](fd, width, height)

        see("› Garden")
        press(b"\r", "Opening private preview")
        press(b"\x1b", "› Garden", "View progress")
        press(b"j", "› Pond", "Open app")
        press(b"\r", "Opening private preview")
        press(b"\x1b", "› Pond")
        try:
            press(b"k", "› Garden")
            os.write(fd, b"\r")
            time.sleep(.35)
            assert calls.read_text().splitlines() == ["open", "open"], calls.read_text()
        finally:
            wait.unlink()
        time.sleep(.55)
        assert calls.read_text().splitlines() == ["open", "open"], calls.read_text()
        press(b"l", "Run history")
        press(b"\x1b", "Enter Open app")
        press(b"\r", "Opened Garden.")
        assert calls.read_text().splitlines() == ["open", "open", "open", "browser"]
        print(f"PASS {width}×{height} · independent pending apps and explicit reopen")


def delayed_open(home):
    app, library, _ = fixture(home, False)
    wait = library / "wait"
    wait.touch()
    with terminal(app, library, 34, 18) as fd:
        def see(text):
            return read_frame(fd, 34, 18, lambda frame: text in frame)

        see("› Garden")
        os.write(fd, b"\r")
        see("Opening private preview")
        os.write(fd, b"l")
        see("Run history")
        os.write(fd, b"\x1b")
        see("Request in progress")
        os.write(fd, b"\r")
        time.sleep(.15)
        os.write(fd, b"\t")
        see("Reading list")
        wait.unlink()
        time.sleep(.5)
        assert (library / "calls").read_text().splitlines() == ["open"]
        os.write(fd, b"\t")
        assert "Opening private" not in see("s Stop app")


def minimum_width(home):
    app, library, _ = fixture(home, False)
    calls = library / "calls"
    calls.touch()
    with terminal(app, library, 30, 12, with_resize=True) as (fd, resize):
        def check(width, height):
            frame = read_frame(fd, width, height, lambda f: "› Garden" in f)
            assert frame.splitlines()[0].strip() == "SideWork Projects Explore", frame
            assert "Tab" in frame.splitlines()[-1], frame

        check(30, 12)
        for width, height in [(29, 12), (30, 8)]:
            resize(width, height)
            output = bytearray()
            deadline = time.monotonic() + 3
            while b"Enlarge pane" not in output:
                assert time.monotonic() < deadline
                if select.select([fd], [], [], .05)[0]:
                    output.extend(os.read(fd, 65536))
            for key in [b"\r", b"g", b"s", b"h", b"\t"]:
                os.write(fd, key)
                time.sleep(.05)
            resize(30, 9)
            check(30, 9)
            assert not calls.read_text()
        print("PASS 30×12 and 30×9 · separated tab names and no actions below either minimum")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        minimum_width(Path(directory))
    with tempfile.TemporaryDirectory() as directory:
        damaged_files(Path(directory))
    with tempfile.TemporaryDirectory() as directory:
        delayed_open(Path(directory))
    with tempfile.TemporaryDirectory() as directory:
        fast_switch(Path(directory))
    for size in [(34, 18), (95, 28)]:
        with tempfile.TemporaryDirectory() as directory:
            changed_app(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            long_app_name(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            damaged_events(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            chat_link(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            delayed_reentry(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            replaced_preview(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            grouped_edits(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            input_batches(Path(directory), *size)
        with tempfile.TemporaryDirectory() as directory:
            overlapping_apps(Path(directory), *size)
        for legacy in (False, True):
            with tempfile.TemporaryDirectory() as directory:
                check(Path(directory), legacy, *size)
