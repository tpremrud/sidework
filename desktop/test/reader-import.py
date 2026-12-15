"""The latest explicit paste wins over older files and late background reads."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
helpers = runpy.run_path(str(ROOT / 'desktop/test/reader-return.py'))
feed, PTY = (helpers[name] for name in ('feed', 'PTY'))
BASE = 'https://example.org/river'
HOOK = """
import childProcess from 'node:child_process';
import {syncBuiltinESMExports} from 'node:module';
const run = childProcess.execFile;
let migrations = 0, lost = false;
childProcess.execFile = function (file, args, options, done) {
  if (!args.some(arg => arg.endsWith('/feed.py'))) return run(file, args, options, done);
  if (args.includes('import') && ++migrations === 1) {
    const child = run(file, args, options, done);
    const end = child.stdin.end.bind(child.stdin);
    child.stdin.end = input => { setTimeout(() => end(input), 650); return child.stdin; };
    return child;
  }
  if (args.includes('list') && migrations === 2 && !lost) {
    lost = true;
    return run(file, args, options, () => done(new Error('failed'), '', 'private'));
  }
  return run(file, args, options, done);
};
syncBuiltinESMExports();
"""


def check(library, width, height):
    library.mkdir()
    hook = library / 'delayed-import.mjs'
    hook.write_text(HOOK)
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(library), NODE_OPTIONS='--import=' + hook.as_uri()):
        for fragment in ['earlier', 'later']:
            subprocess.run(['node', '--input-type=module', '-e',
                            'import {saveLink} from "./desktop/library.mjs";saveLink(process.argv[1]);',
                            BASE + '#' + fragment], cwd=ROOT, check=True)
        with PTY['terminal'](ROOT, library, width, height) as fd:
            def press(key, text):
                if key:
                    os.write(fd, key)
                return PTY['read_frame'](fd, width, height, lambda frame: text in frame)

            press(b'', 'Daily project brief')
            press(b'\t', 'Reading list')
            press(b'x', 'Reading list · Saved')
            first = press(b'\r', 'LINK ONLY')
            assert BASE + '#later' in ''.join(first.split()), first
            press(b'\x1b', 'Reading list')
            press(b'a', 'Save reading links')
            press(b'\x1b[200~' + BASE.encode() + b'#latest\tCurrent\x1b[201~', 'latest')
            saved = press(b'\r', 'Reading list · Saved')
            assert '› ★' in saved and 'river' in saved, saved
            time.sleep(.8)
            with closing(feed.connect()) as db:
                row = feed.show(db)['articles'][0]
                assert row['fragment'] == 'latest', row
                feed.mark(db, BASE, 'dismiss')
                feed.mark(db, BASE, 'restore')
            press(b'\t', 'Daily project brief')
            press(b'\t', 'Reading list · Saved')
            press(b'x', 'Reading list · Read')
            final = press(b'\r', 'LINK ONLY')
            assert BASE + '#latest' in ''.join(final.split()), final
    print(f'PASS {width}×{height} · latest anchor after a delayed read, failed refresh and restore')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for columns, rows in [(34, 18), (95, 28)]:
            check(Path(tmp) / str(columns), columns, rows)
