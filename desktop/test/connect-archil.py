"""Exercise the setup view against a controlled CLI in a throwaway home and library."""
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
first = runpy.run_path(str(ROOT / "desktop/test/first-minute.py"))
terminal = first["HELPERS"]["terminal"]
read_frame = first["HELPERS"]["read_frame"]
ENTER, ESC, DOWN = b"\r", b"\x1b", b"\x1b[B"


def prepare(app):
    first["copy_app"](app)
    (app / "apps").unlink()  # Only the throwaway symlink.
    dist = app / "apps/node_modules/disk/dist"
    dist.mkdir(parents=True)
    shutil.copyfile(ROOT / "desktop/test/fixtures/archil-cli.fixture", dist / "archil-cli.mjs")
    shutil.copyfile(ROOT / "desktop/archil-job-check.py", app / "desktop/archil-job-check.py")
    shutil.copyfile(ROOT / 'apps/registry.mjs', app / 'apps/registry.mjs')
    if "ArchilSetup" in (app / "desktop/projects.mjs").read_text():
        return True
    # On the standalone setup branch, mount only the view with the same terminal budget.
    (app / "desktop/main.mjs").write_text("""
import React, {useEffect, useState} from 'react';
import {Box, Text, render, useApp, useInput, useWindowSize} from 'ink';
import {ArchilSetup} from './archil-setup.mjs';
const h = React.createElement;
function Host() {
  const {columns,rows}=useWindowSize();
  const {exit}=useApp();
  const [open,setOpen]=useState(false);
  useInput((input,key)=>{if(key.return)setOpen(true);if(input==='q')exit();},{isActive:!open});
  const [ready, setReady]=useState(false);
  useEffect(()=>setReady(true),[]);
  if(!ready)return null;
  const width=columns-4, height=rows-4;
  const rule=h(Text,null,'─'.repeat(width));
  return h(Box,{width:columns,height:rows,flexDirection:'column',paddingX:2},
    h(Text,null,'SideWork Projects Explore'),rule,
    h(Box,{width,height},open?h(ArchilSetup,{width,height,onClose:()=>setOpen(false)}):
      h(Text,null,'› Connect to Archil')),rule,h(Text,null,' '));
}
await render(h(Host),{alternateScreen:true, interactive:true}).waitUntilExit();
""")
    return False


def run(app, root, integrated, width, height, capture=None):
    home = root / str(width)
    home.mkdir()
    library = home / 'data'
    scenario = home / 'scenario'
    commands = home / 'commands'
    saved = library / 'archil-selection.json'
    env = dict(HOME=str(home), PATH=os.environ["PATH"], TERM="xterm-256color", LANG="en_US.UTF-8")

    def view(*words, key=b'', label=None):
        if key:
            os.write(fd, key)
        frame = read_frame(fd, width, height, lambda f: all(word in f for word in words))
        assert not any(s in frame for s in ('NEVER-SHOW', 'z9Z9', 'example.invalid', str(home))), frame
        if label and capture:
            (capture / f'{width}x{height}-{label}.txt').write_text(frame)
        return frame

    def open_setup():
        if integrated:
            view('› Snake')
            for entry in ('› Treasury', '› Django', '› Connect to Archil'):
                view(entry, key=DOWN)
        else:
            view('› Connect to Archil')
        return view('Use existing profile', 'Sign in with browser', 'Use private key', 'Stay local',
                    'Account unchecked', key=ENTER, label='menu' if not saved.exists() else 'restart')

    def sign_in():
        view('› Sign in with browser', key=DOWN)
        view('regional', 'API key', 'CLI default', 'b Open browser', key=ENTER, label='consent')
        os.write(fd, ENTER)
        time.sleep(0.12)
        assert not commands.exists() or 'login' not in commands.read_text(), 'Repeated Enter started login'

    def existing(mode):
        scenario.write_text(mode)
        view('Choose profile', 'work', key=ENTER)
        os.write(fd, ENTER)

    with patch.dict(os.environ, env, clear=True), terminal(app, library, width, height) as fd:
        scenario.write_text('approval')
        open_setup()
        sign_in()
        assert not commands.exists() and not saved.exists()
        view('Waiting for approval', key=b'b')
        view('Choose Disk', 'garden', 'market', 'demo', 'aws-us-east-1', label='disks')
        view('› market', key=DOWN)
        view('Enter Verify access', 'market', 'No compute', key=ENTER, label='review')
        assert not saved.exists()
        result = view('Disk visible', 'Runner setup required', 'Compute untested', key=ENTER, label='verified')
        assert '00005678' in result, result
        assert json.loads(saved.read_text()) == {'region':'aws-us-east-1', 'id':'dsk-0000000000005678'}
        assert saved.stat().st_mode & 0o777 == 0o600
        assert commands.read_text().count('login') == 1
        assert commands.read_text().count('disk get dsk-0000000000005678') == 1
        view('App setup', 'ARCHIL_DISK_ID', 'SIDEWORK_ARCHIL_KEY_FILE', key=b'1', label='app')
        view('Job setup', 'SIDEWORK_ARCHIL_DISK_ID', 'SIDEWORK_PYTHON', key=b'2', label='job')
        view('Disk visible', key=ESC)
        view('› Connect to Archil', key=ESC)
        previous = saved.read_bytes()
        commands.write_text('')

    with patch.dict(os.environ, env, clear=True), terminal(app, library, width, height) as fd:
        assert '00005678' in open_setup()
        assert not commands.read_text()
        existing('expired')
        view('› market', 'Choose Disk')
        view('› garden', key=b'k')
        view('Enter Verify access', key=ENTER)
        view('Access denied', 'Last Disk unchanged', key=ENTER, label='denied')
        assert saved.read_bytes() == previous
        view('Use existing profile', key=ENTER, label='recover')
        existing('single')
        view('› garden')
        view('Enter Verify access', key=ENTER)
        view('Disk visible', '00001234', key=ENTER, label='recovered')
        previous = saved.read_bytes()
        assert json.loads(previous)['id'] == 'dsk-0000000000001234'
        for mode, error in [('empty', 'No Disks'), ('region','Wrong region'), ('revoked','Access denied')]:
            view('Use existing profile', key=b'c' if mode == 'empty' else ENTER)
            existing(mode)
            view(error, 'Last Disk unchanged')
            assert saved.read_bytes() == previous
        for mode, error in [('timeout','Timed out'), ('denied','Cancelled'), ('wait','Cancelled')]:
            scenario.write_text(mode)
            commands.write_text('')
            view('Use existing profile', key=ENTER)
            sign_in()
            view('Waiting for approval', key=b'b')
            if mode == 'wait':
                for _ in range(100):
                    if (home / 'waiting').exists():
                        break
                    time.sleep(0.02)
                assert (home / 'waiting').exists()
                os.write(fd, ESC)
            view(error, 'Last Disk unchanged')
            assert saved.read_bytes() == previous
            assert commands.read_text().count('login') == 1
        view('Use existing profile', key=ENTER)
        view('› Sign in with browser', key=DOWN)
        view('› Use private key', key=DOWN)
        view('› Stay local', key=DOWN)
        view('› Connect to Archil', key=ENTER)
    print(f'PASS {width}×{height} · {"Projects" if integrated else "isolated view"} · simulated approval, exact Disk, restart, expiry, recovery, region, denial, timeout, cancellation')


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        root = Path(temp)
        app = root / 'app'
        integrated = prepare(app)
        for width, height in [(34, 18), (95, 28)]:
            run(app, root, integrated, width, height, Path(sys.argv[1]) if len(sys.argv) > 1 else None)
