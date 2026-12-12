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


def select_setup(press, integrated):
    if not integrated:
        return press(None, '› Connect to Archil')
    press(None, '› Snake')
    for entry in ('› Treasury', '› Django', '› Connect to Archil'):
        press(DOWN, entry)


def run(app, root, integrated, width, height, capture=None):
    home = root / str(width)
    home.mkdir()
    library = home / 'data'
    scenario = home / 'scenario'
    commands = home / 'commands'
    saved = library / 'archil-selection.json'
    env = dict(HOME=str(home), PATH=os.environ["PATH"], TERM="xterm-256color", LANG="en_US.UTF-8")

    captured = set()

    def view(*words, key=b'', label=None):
        if key:
            os.write(fd, key)
        frame = read_frame(fd, width, height, lambda f: all(word in f for word in words))
        assert not any(s in frame for s in ('NEVER-SHOW', 'z9Z9', 'example.invalid', str(home))), frame
        if label and capture:
            assert label not in captured, f'Duplicate capture {label}'
            captured.add(label)
            (capture / f'{width}x{height}-{label}.txt').write_text(frame)
        return frame

    def open_setup(label=None):
        select_setup(lambda key, *words: view(*words, key=key), integrated)
        return view('Use existing profile', 'Sign in with browser', 'Use private key', 'Stay local',
                    'Account unchecked', key=ENTER, label=label)

    def sign_in(label=None):
        view('› Sign in with browser', key=DOWN)
        view('regional', 'API key', 'CLI default', 'b Open browser', key=ENTER, label=label)
        os.write(fd, ENTER)
        time.sleep(0.12)
        assert not commands.exists() or 'login' not in commands.read_text(), 'Repeated Enter started login'

    def existing(mode):
        scenario.write_text(mode)
        view('Choose profile', 'work', key=ENTER)
        os.write(fd, ENTER)

    with patch.dict(os.environ, env, clear=True), terminal(app, library, width, height) as fd:
        scenario.write_text('single')
        open_setup()
        os.write(fd, b'\x1b[200~\r\x1b[201~')
        time.sleep(0.16)
        assert not commands.exists()
        view('› Sign in with browser', key=DOWN + b'\x1b[13u')
        time.sleep(0.16)
        assert not commands.exists(), 'Batched movement acted on a stale profile'

    # A second event in one input batch must not act on a pane we just left.
    for batch in [b'\t\x1b[98u', b'\t\x1b[13u', b'\x1b[27u\x1b[98u']:
        with patch.dict(os.environ, env, clear=True), terminal(app, library, width, height) as fd:
            scenario.write_text('wait')
            open_setup()
            sign_in()
            view('Reading list' if batch.startswith(b'\t') and integrated else
                 '› Connect to Archil' if batch.startswith(b'\t') else 'Use existing profile', key=batch)
            time.sleep(0.24)
            assert not commands.exists(), ('Late action', batch, commands.read_text())

    with patch.dict(os.environ, env, clear=True), terminal(app, library, width, height) as fd:
        scenario.write_text('changed-default')
        open_setup('menu')
        sign_in('consent')
        assert not commands.exists() and not saved.exists()
        for chord in [b'\x1b[98;9u', b'\x1b[98;17u', b'\x1b[98;1:2u']:
            os.write(fd, chord)
        view('Paste ignored', key=b'\x1b[200~b\x1b[201~')
        time.sleep(0.2)
        assert not commands.exists() and not saved.exists()
        view('Waiting for approval', key=b'b')
        view('Choose Disk', 'garden', 'market', 'demo', 'aws-us-east-1', label='disks')
        view('› market', key=DOWN + b'\x1b[13u')
        os.write(fd, ENTER)
        time.sleep(0.01)
        view('v Verify access', 'market', 'No compute', 'Old projects', key=ENTER, label='review')
        time.sleep(0.2)
        view('Paste ignored', key=b'\x1b[200~v\x1b[201~')
        time.sleep(0.2)
        assert not saved.exists() and 'disk get' not in commands.read_text()
        result = view('Disk visible', 'Runner setup required', 'Compute untested', 'This shell', 'Disk region · aws-us-east-1', key=b'v', label='verified')
        assert '00005678' in result, result
        assert json.loads(saved.read_text()) == {'region':'aws-us-east-1', 'id':'dsk-0000000000005678'}
        assert saved.stat().st_mode & 0o777 == 0o600
        assert commands.read_text().count('login') == 1
        assert commands.read_text().count('disk get dsk-0000000000005678') == 1
        view('App setup', 'ARCHIL_DISK_ID', 'dsk-0000000000005678', 'aws-us-east-1', 'SIDEWORK_ARCHIL_KEY_FILE', key=b'1', label='app')
        view('Job setup', 'SIDEWORK_ARCHIL_DISK_ID', 'dsk-0000000000005678', 'aws-us-east-1', 'SIDEWORK_PYTHON', key=b'2', label='job')
        view('Disk visible', key=ESC)
        view('› Connect to Archil', key=ESC)
        previous = saved.read_bytes()
        commands.write_text('')

    with patch.dict(os.environ, env, clear=True), terminal(app, library, width, height) as fd:
        assert '00005678' in open_setup('restart')
        assert not commands.read_text()
        scenario.write_text('current')
        view('› ' + (home / 'approved').read_text(), 'Default', 'aws-us-east-1', key=ENTER, label='profile')
        view('› market', 'Choose Disk', key=ENTER)
        assert 'login' not in commands.read_text()
        view('Use existing profile', key=ESC)
        existing('expired')
        view('› market', 'Choose Disk')
        view('› garden', key=b'k')
        view('v Verify access', key=ENTER)
        view('Access denied', 'Last Disk unchanged', key=b'v', label='denied')
        assert saved.read_bytes() == previous
        view('Use existing profile', key=ENTER, label='recover')
        existing('single')
        view('› garden')
        view('v Verify access', key=ENTER)
        view('Disk visible', '00001234', key=b'v', label='recovered')
        previous = saved.read_bytes()
        assert json.loads(previous)['id'] == 'dsk-0000000000001234'
        view('Use existing profile', key=b'c')
        existing('single')
        view('› garden')
        view('v Verify access', key=ENTER)
        gets = commands.read_text().count('disk get')
        scenario.write_text('swapped')
        view('Profile changed', 'Last Disk unchanged', key=b'v')
        assert saved.read_bytes() == previous and commands.read_text().count('disk get') == gets
        for mode, error in [('empty', 'No Disks'), ('region','Wrong region'), ('revoked','Access denied'),
                            ('none', 'No saved profiles'), ('old', 'CLI version mismatch')]:
            view('Use existing profile', key=ENTER)
            if mode in ('none', 'old'):
                scenario.write_text(mode)
                os.write(fd, ENTER)
            else:
                existing(mode)
            view(error, 'Last Disk unchanged')
            assert saved.read_bytes() == previous
        view('Use existing profile', key=ENTER)
        existing('mixed')
        frame = view('› garden', 'Disk unavailable', 'Choose another Disk')
        assert 'Enter Review' not in frame
        view('› market', 'Enter Review', key=DOWN)
        view('v Verify access', key=ENTER)
        view('› market', key=ESC)
        view('Use existing profile', key=ESC)
        existing('unavailable')
        frame = view('No available Disks')
        assert 'Enter Review' not in frame
        view('Use existing profile', key=ESC)
        view('› Sign in with browser', key=DOWN)
        scenario.write_text('old')
        view('b Open browser', key=ENTER)
        assert 'If you approved' not in view('CLI version mismatch', key=b'b')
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
    if width == 34:
        # Let a real child hit its timeout. The CLI read alone cannot replace the old choice.
        sdk = app / 'apps/node_modules/disk/dist'
        (sdk / 'index.mjs').write_text("""
export class Archil {
  disks = {get: async () => new Promise(resolve => setTimeout(resolve, 30_000))};
}
""")
        (sdk / 'tunnel.mjs').write_text('export function forwardPort() {}')
        keyfile = home / 'app-key'
        keyfile.write_text('test')
        keyfile.chmod(0o600)
        env.update(ARCHIL_REGION='aws-us-east-1', ARCHIL_DISK_ID='dsk-0000000000005678',
                   SIDEWORK_ARCHIL_KEY_FILE=str(keyfile))
        with patch.dict(os.environ, env, clear=True), terminal(app, library, width, height) as fd:
            assert '00001234' in open_setup('after-recovery')
            existing('two')
            view('› garden')
            view('› market', key=DOWN)
            view('v Verify access', key=ENTER)
            view('Checking Disk access', key=b'v')
            time.sleep(15)
            view('App  Timed out', 'Last Disk unchanged', label='runner-timeout')
            assert saved.read_bytes() == previous
    print(f'PASS {width}×{height} · {"Projects" if integrated else "isolated view"} · simulated approval, exact Disk, restart, expiry, recovery, region, denial, timeout, cancellation')


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        root = Path(temp)
        app = root / 'app'
        integrated = prepare(app)
        for width, height in [(34, 18), (95, 28)]:
            run(app, root, integrated, width, height, Path(sys.argv[1]) if len(sys.argv) > 1 else None)
