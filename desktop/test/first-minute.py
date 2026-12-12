"""Follow visible first-visit actions, then damage only a temporary copy of each receipt."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
HELPERS = runpy.run_path(str(ROOT / 'desktop/test/snake-card.py'))


def copy_app(app):
    desktop = app / 'desktop'
    desktop.mkdir(parents=True)
    for module in (ROOT / 'desktop').glob('*.mjs'):
        shutil.copyfile(module, desktop / module.name)
    shutil.copytree(ROOT / 'desktop/receipts', desktop / 'receipts')
    for path in ('desktop/node_modules', 'desktop/articles', 's3jobs', 'spikes', 'apps', 'runtime'):
        (app / path).symlink_to(ROOT / path, target_is_directory=True)


def check(app, library, width, height):
    day = app / 'desktop/receipts/treasury-day.json'
    receipt = app / 'desktop/receipts/treasury-handoff.json'
    original = day.read_bytes()
    with HELPERS['terminal'](app, library, width, height) as fd:
        def screen(*expected):
            return HELPERS['read_frame'](fd, width, height, lambda frame: all(x in frame for x in expected))

        def press(key, *expected):
            os.write(fd, key)
            return screen(*expected)

        brief = screen('› Snake · Score 1 restored', 'Enter View restore result', 'Recorded on Archil')
        assert 'Tab' in brief.splitlines()[0], brief
        press(b'v', 'Django compatibility')
        press(b'\r', 'RECORDED SOURCE')
        press(b'\x1b', 'Django compatibility')
        press(b'\x1b', '› Snake', 'Enter View restore result')
        game = press(b'\r', 'Enter Compare Treasury answers', '3 rounds matched')
        assert 'Sandbox stopped and restarted' in game
        assert game.count('Move 2 · Score 1') == 2 and 'move 3' in game, game
        press(b'l', 'Snake trace excerpt', 'Game saved to Archil Disk')
        press(b'\x1b', 'Enter Compare Treasury answers')
        press(b'\x1b', '› Snake', 'Enter View restore result')
        trace = app / 'desktop/receipts/snake-restore.txt'
        saved = trace.read_bytes()
        trace.write_bytes(saved.replace(b'score 1', b'score 2'))
        failed = press(b'\r', 'Trace unavailable', 'Retry reading trace')
        assert '3 rounds matched' not in failed, failed
        brief = press(b'\x1b', '› Snake · Trace unavailable', 'Retry reading trace')
        assert 'Score 1 restored' not in brief, brief
        trace.write_bytes(saved)
        press(b'\r', '3 rounds matched')
        trace.unlink()
        press(b'l', 'Trace unavailable', 'Retry reading trace')
        trace.write_bytes(saved)
        press(b'\r', '3 rounds matched')
        press(b'\x1b', '› Snake', 'Enter View restore result')
        press(b'\r', 'Enter Compare Treasury answers')
        press(b'\r', 'Enter Check both on this Mac', '$845.261B', '$711.354B')
        press(b'\r', 'Checked on this Mac', 'Exact match', '$133.907B high', '$711.354B')
        press(b'\x1b[B', 'Recheck on this Mac')
        day.write_bytes(original.replace(b'20665', b'20666'))
        failed = press(b'\r', 'Daily inputs changed', 'Retry local check')
        assert 'Exact match' not in failed and 'Checked on this Mac' not in failed, failed
        day.write_bytes(original)
        press(b'\r', 'Exact match', 'Checked on this Mac')
        moved = receipt.rename(receipt.with_suffix('.missing'))
        failed = press(b'\r', 'Worker receipt missing', 'Retry local check')
        assert 'Exact match' not in failed and str(app) not in failed, failed
        moved.rename(receipt)
        press(b'\r', 'Exact match')
        press(b'\x1b', '› Treasury · Two answers', 'Enter Compare the workers')
        press(b'\t', 'Explore', 'Reading list', '↵ read')
        press(b'\r', 'Earthrise', 'Esc')
        press(b'\x1b', 'Reading list')
        press(b'\t', '› Treasury · Two answers')
        press(b'\r', 'Check both on this Mac', 'Read-only verifier', 'A third worker', 'without a model.')
        press(b'\x1b', '› Treasury')
        press(b'\x1b[B', '› Django', 'Enter Open walkthrough')
        press(b'\r', 'Django compatibility', 'Esc back')
        press(b'\r', 'o open original')
        press(b'\x1b', 'Django compatibility', 'Esc back')
        press(b'\x1b', '› Django', 'Daily project brief')
        press(b'\x1b[B', '› Connect to Archil', 'Choose a connection')
        frame = press(b'\r', 'Account unchecked')
        assert 'TEST_PRIVATE' not in frame, frame
        if 'ArchilSetup' in (app / 'desktop/projects.mjs').read_text():
            assert 'Use existing profile' in frame and 'Stay local' in frame, frame
            press(b'j', '› Sign in with browser')
            conflict = press(b'\r', 'Unset ARCHIL_API_KEY', 'Last Disk unchanged')
            assert 'TEST_PRIVATE' not in conflict and 'Open browser' not in conflict, conflict
            press(b'\r', 'Use private key')
        else:
            assert 'Key source' in frame and 'Disk ID' in frame and 'Recheck local files' in frame, frame
            press(b'\r', 'Local settings rechecked.')
        press(b'\x1b', '› Connect to Archil')
    with HELPERS['terminal'](app, library, width, height) as fd:
        screen('› Snake · Score 1 restored', 'Enter View restore result')
    trace.unlink()
    with HELPERS['terminal'](app, library, width, height) as fd:
        brief = screen('› Snake · Trace unavailable', 'Retry reading trace')
        assert 'Score 1 restored' not in brief
    trace.write_bytes(saved)
    print(f'PASS · {width}×{height} · restore trace, answers, local check, damage, retry, focus and relaunch')


def returning(app, library, width, height):
    capture = runpy.run_path(str(ROOT / 'desktop/test/project-replay.py'))['capture']
    capture(library, '3.11 and 3.12')
    for invalid in ('FAKE_PRIVATE_METADATA', '{"project":"Snake","status":"Stopped","events":[null]}'):
        (library / 'snake-preview.json').write_text(invalid)
        with HELPERS['terminal'](app, library, width, height) as fd:
            frame = HELPERS['read_frame'](fd, width, height, lambda f: 'Snake preview unavailable.' in f)
            assert '› Django sources collected' in frame and 'FAKE' not in frame, frame
    # A local registration in a second process must not change the meaning of Enter.
    with HELPERS['terminal'](app, library, width, height) as fd:
        HELPERS['read_frame'](fd, width, height, lambda f: '› Django sources collected' in f)
        subprocess.run(['node', '--input-type=module', '-e',
                        'import {registerApp} from "./apps/registry.mjs"; await registerApp("./snake");'],
                       cwd=ROOT, env=dict(os.environ, SIDEWORK_DATA_DIR=str(library)), check=True)
        frame = HELPERS['read_frame'](fd, width, height, lambda f: '  Snake · ' in f and '› Django' in f and f.count('Snake · ') >= 2)
        assert '› Django sources collected' in frame and 'Enter View result' in frame, frame
    with HELPERS['terminal'](app, library, width, height) as fd:
        HELPERS['read_frame'](fd, width, height, lambda f: '› Snake · ' in f and 'Enter Open app' in f)
    print(f'PASS · {width}×{height} · damaged data, late app registration, stable selection, real work first')



def delayed_registry(app):
    """Hold a local registration until the test releases it, without starting an app."""
    copy_app(app)
    (app / 'apps').unlink()  # only the symlink in the temporary copy
    (app / 'apps').mkdir()
    original = (ROOT / 'apps/registry.mjs').as_uri()
    (app / 'apps/registry.mjs').write_text("""
import {existsSync, writeFileSync} from 'node:fs';
import {setTimeout as delay} from 'node:timers/promises';
import {registerApp as register} from 'ORIGINAL';
export * from 'ORIGINAL';
export async function registerApp(folder) {
  writeFileSync('started', '');
  while (!existsSync('release')) await delay(20);
  return register(folder);
}
""".replace('ORIGINAL', original))


def leave_registration(app, library):
    delayed_registry(app)
    with HELPERS['terminal'](app, library, 34, 18) as fd:
        def frame(*words):
            return HELPERS['read_frame'](fd, 34, 18, lambda f: all(w in f for w in words))
        frame('› Snake · Score')
        os.write(fd, b'a')
        frame('Add a prepared app')
        os.write(fd, b'\x1b[200~' + os.fsencode(ROOT / 'snake') + b'\x1b[201~')
        HELPERS['read_frame'](fd, 34, 18, lambda f: '/snake' in ''.join(f.split()))
        os.write(fd, b'\r')
        for _ in range(100):
            if (app / 'started').exists():
                break
            time.sleep(.02)
        assert (app / 'started').exists()
        os.write(fd, b'\x1b')
        frame('Enter View restore result')
        os.write(fd, b'j')
        frame('› Treasury', 'Enter Compare the workers')
        (app / 'release').touch()
        # The imported app and the recording must both be visible before we judge focus.
        result = HELPERS['read_frame'](fd, 34, 18, lambda f: f.count('Snake · ') == 2)
        assert '› Treasury' in result and 'Enter Compare the workers' in result, result
        folder = app / 'bad-app'
        folder.mkdir()
        (folder / 'sidework-app.json').write_text('PRIVATE_SAMPLE is not JSON')
        os.write(fd, b'a')
        frame('Add a prepared app')
        os.write(fd, b'\x1b[200~' + os.fsencode(folder) + b'\x1b[201~')
        HELPERS['read_frame'](fd, 34, 18, lambda f: '/bad-app' in ''.join(f.split()))
        os.write(fd, b'\r')
        error = frame('Check the JSON')
        assert 'PRIVATE_SAMPLE' not in error
        os.write(fd, b'\x1b')
        frame('› Treasury')
    print('PASS · a local import that finishes after Escape leaves the new selection alone')


def long_list(app, library):
    links = ''.join(f'https://example.org/{i}\tArticle {i}\n' for i in range(12))
    subprocess.run(['python3', '-B', 's3jobs/feed.py', 'import'], cwd=ROOT,
                   env=dict(os.environ, SIDEWORK_DATA_DIR=str(library)), input=links.encode(),
                   check=True, stdout=subprocess.DEVNULL)
    for width, height in [(34, 18), (64, 14)]:
        with HELPERS['terminal'](app, library, width, height) as fd:
            def frame(*words):
                return HELPERS['read_frame'](fd, width, height, lambda f: all(w in f for w in words))
            frame('› Snake · Score')
            os.write(fd, b'\t')
            start = frame('› Apollo', 'Article ')
            assert '↵ read' in start, start
            os.write(fd, b'j')
            assert '↵ read' in frame('› Why stars')
            os.write(fd, b'j')
            link = frame('› ★ Article')
            assert 'Link only' in link and '↵' in link, link
    print('PASS · long reading lists keep the selected article action and availability visible')


if __name__ == '__main__':
    for name in ('ARCHIL_REGION', 'ARCHIL_DISK_ID', 'SIDEWORK_ARCHIL_KEY_FILE'):
        os.environ.pop(name, None)
    os.environ['ARCHIL_API_KEY'] = 'TEST_PRIVATE'
    os.environ['SIDEWORK_ARCHIL_MODULES'] = '/missing/TEST_PRIVATE'
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        copy_app(root / 'app')
        for size in [(34, 18), (95, 28)]:
            check(root / 'app', root / f'library-{size[0]}', *size)
            returning(root / 'app', root / f'returning-{size[0]}', *size)
        long_list(root / 'app', root / 'reading')
        leave_registration(root / 'delayed', root / 'projects')
