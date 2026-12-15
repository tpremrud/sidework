"""Exercise optional Projects views in an isolated copy with local Ink fixtures."""
import json
import os
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
first = runpy.run_path(str(ROOT / "desktop/test/first-minute.py"))
terminal = first["HELPERS"]["terminal"]
read_frame = first["HELPERS"]["read_frame"]


def check(app, library, width, height):
    with terminal(app, library, width, height, with_resize=True) as (fd, resize):
        see, press = first["HELPERS"]["controls"](fd, width, height)

        see("› Snake", "Enter View restore")
        for _ in range(2):
            press(b"j", "› ")
        press(b"j", "› Set up Archil")
        press(b"\r", "Setup form")
        press(b"h", "Setup form h")
        press(b"\x1b", "› Set up Archil")
        press(b"j", "› Run experiment")
        press(b"\r", "Path input", "Esc close")
        press(b"h", "Path input h")
        press(b"q", "Path input hq")
        press(b"\r", "Progress hq")
        press(b"\t", "Reading list", "Projects•")
        if width == 34:
            # Leave the background experiment badge on while the shortcut hint changes.
            for cols in (30, 31, 32, 33, 39, 40, 41, 53, 54, width):
                resize(cols, height)
                frame = read_frame(fd, cols, height, lambda f: "Projects•" in f)
                header = frame.splitlines()[0]
                hint = header.split("Explore", 1)[1].strip()
                assert hint in ("", "⇥", "Tab", "Tab ⇄  q", "Tab switch  ·  q quit"), header
        press(b"\t", "Progress hq")
        press(b"\x1b", "› Run experiment")
        print(f"PASS {width}×{height} · setup, editing, experiment badge and return")


with TemporaryDirectory() as temp:
    root = Path(temp)
    app = root / "app"
    first["copy_app"](app)
    (app / "desktop/archil-setup.mjs").write_text("""
export const setupEntry = {id:'archil-setup',kind:'setup',headline:'Set up Archil',action:'Setup'};
import React, {useState} from 'react';
import {Text, useInput} from 'ink';
export function ArchilSetup({onClose}) {
  const [value, setValue] = useState('');
  useInput((input, key) => key.escape ? onClose() : setValue(value + input));
  return React.createElement(Text, null, 'Setup form ' + value);
}
""")
    (app / "desktop/experiment.mjs").write_text("""
import React, {useEffect, useState} from 'react';
import {Text, useInput} from 'ink';
export const experimentHelp = () => 'Esc close';
export function Experiment({active, onEditingChange, onBadge, onClose}) {
  const [value, setValue] = useState('');
  const [editing, setEditing] = useState(true);
  useEffect(() => {onEditingChange(editing);}, [editing, onEditingChange]);
  useEffect(() => {onBadge(!active);}, [active, onBadge]);
  useInput((input, key) => {
    if (key.escape) onClose();
    else if (key.return) setEditing(false);
    else if (editing) setValue(value + input);
  }, {isActive: active});
  return active && React.createElement(Text, null, (editing ? 'Path input ' : 'Progress ') + value);
}
""")
    (app / "desktop/app-detail.mjs").write_text("""
export function appDetail(add, app, history) {
  add(app.name);
  add(history ? 'Recovery history' : 'Recovery detail');
}
""")
    for width, height in [(34, 18), (95, 28)]:
        library = root / f"data-{width}"
        check(app, library, width, height)
        subprocess.run(["node", "--input-type=module", "-e",
                        "import {registerApp} from './apps/registry.mjs'; await registerApp('./snake');"],
                       cwd=ROOT, env={**os.environ, "SIDEWORK_DATA_DIR": str(library)}, check=True)
        with terminal(app, library, width, height) as fd:
            read_frame(fd, width, height, lambda f: "Enter Open app" in f)
            os.write(fd, b"l")
            read_frame(fd, width, height, lambda f: "Recovery history" in f)
            os.write(fd, b"\x1b")
            read_frame(fd, width, height, lambda f: "Enter Open app" in f)
            print(f"PASS {width}×{height} · app history adapter")
        state = next((library / "apps").glob("*/app.json")).with_name("state.json")
        state.write_text(json.dumps({"status":"stopped", "events":[None]}))
        with terminal(app, library, width, height) as fd:
            read_frame(fd, width, height, lambda f: "Enter Resume app" in f)
            os.write(fd, b"l")
            invalid = read_frame(fd, width, height, lambda f: "Invalid event" in f)
            assert "Recovery history" not in invalid, invalid
