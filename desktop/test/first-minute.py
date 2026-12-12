"""Follow visible first-visit actions, then damage only a temporary copy of each receipt."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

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

        screen('› Snake · Score 1 restored', 'Enter View restore result', 'Recorded on Archil')
        press(b'v', 'Django compatibility')
        press(b'\r', 'RECORDED SOURCE')
        press(b'\x1b', 'Django compatibility')
        press(b'\x1b', '› Snake', 'Enter View restore result')
        game = press(b'\r', 'Enter Compare Treasury answers', '3 rounds matched')
        assert 'Sandbox stopped and restarted' in game
        assert game.count('Move 2 · Score 1') == 2 and 'move 3' in game, game
        press(b'l', 'Original Snake trace', 'Game saved to Archil Disk')
        press(b'\x1b', 'Enter Compare Treasury answers')
        press(b'\x1b', '› Snake', 'Enter View restore result')
        trace = app / 'desktop/receipts/snake-restore.txt'
        saved = trace.read_bytes()
        trace.write_bytes(saved.replace(b'score 1', b'score 2'))
        failed = press(b'\r', 'Trace unavailable', 'Retry reading trace')
        assert '3 rounds matched' not in failed, failed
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
        press(b'\r', 'Check both on this Mac', 'without a model.')
        press(b'\x1b', '› Treasury')
        press(b'\x1b[B', '› Django', 'Enter Open walkthrough')
        press(b'\r', 'Django compatibility', 'Esc back')
        press(b'\r', 'o open original')
        press(b'\x1b', 'Django compatibility', 'Esc back')
        press(b'\x1b', '› Django', 'Daily project brief')
        press(b'\x1b[B', '› Set up Archil', 'Check local setup')
        frame = press(b'\r', 'Account unchecked', 'Key source', 'Disk ID', 'Recheck local files')
        assert 'TEST_PRIVATE' not in frame and 'Missing' in frame, frame
        press(b'\r', 'Local settings rechecked.')
        press(b'\x1b', '› Set up Archil')
    with HELPERS['terminal'](app, library, width, height) as fd:
        screen('› Snake · Score 1 restored', 'Enter View restore result')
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
