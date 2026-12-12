"""Test old Saved links and a slow initial snapshot without contacting a provider."""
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
feed, PTY, publish = (helpers[name] for name in ('feed', 'PTY', 'publish'))

DELAY = """
import childProcess from 'node:child_process';
import {syncBuiltinESMExports} from 'node:module';
const run = childProcess.execFile;
let first = true;
childProcess.execFile = function (file, args, options, done) {
  if (first && args.includes('list') && args.some(value => value.endsWith('/feed.py'))) {
    first = false;
    return run(file, args, options, (...result) => setTimeout(() => done(...result), 400));
  }
  return run(file, args, options, done);
};
syncBuiltinESMExports();
"""


def check(library, width, height):
    def press(key, text):
        if key:
            os.write(fd, key)
        return PTY['read_frame'](fd, width, height, lambda frame: text in frame)

    library.mkdir()
    hook = library / 'delay.mjs'
    hook.write_text(DELAY)
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(library)):
        subprocess.run(['node', '--input-type=module', '-e',
                        'import {saveLink} from "./desktop/library.mjs"; '
                        'saveLink("https://example.org/clouds#favorite");'], check=True, cwd=ROOT)
        publish(library)
        with patch.dict(os.environ, NODE_OPTIONS='--import=' + hook.as_uri()), \
                PTY['terminal'](ROOT, library, width, height) as fd:
            press(b'', 'Daily project brief')
            os.write(fd, b'\t')
            time.sleep(.09)
            inbox = press(b'\r', 'Reading list')
            assert 'Clouds' in inbox and 'Earthrise' in inbox, inbox
            reader = press(b'\r', 'o original')
            assert 'article' not in reader.splitlines()[-3] and 'returned' not in reader, reader
            press(b'\x1b', 'Reading list')
            saved = press(b'x', 'Reading list · Saved')
            assert '★' in saved and 'Cloud cover' in saved, saved
            link = press(b'\r', 'LINK ONLY')
            assert 'https://example.org/clouds#favorite' in ''.join(link.split()), link
            press(b'\x1b', 'Reading list')
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                with closing(feed.connect()) as db:
                    row = next(item for item in feed.show(db)['articles'] if item['url'].endswith('clouds'))
                if row['is_read']:
                    break
                time.sleep(.05)
            assert row['saved'] and row['is_read'] and row['fragment'] == 'favorite', row
    print(f'PASS {width}×{height} · delayed first list and saved fragment after rediscovery')


def check_tracking(library, width, height):
    def press(key, text):
        if key:
            os.write(fd, key)
        return PTY['read_frame'](fd, width, height, lambda frame: text in frame)

    url = 'https://science.nasa.gov/resource/apollo-8s-iconic-earthrise/'
    tracking = url + '?utm_source=review#caption'
    other = url + '?edition=revised#part'
    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Daily project brief')
        press(b'\t', 'Earthrise')
        press(b'\r', 'SIDEWORK SUMMARY')
        passage = press(b'\x1b[B' * 6, '7–').splitlines()[2:6]
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(library)), closing(feed.connect()) as db:
        feed.imported(db, tracking)
    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Daily project brief')
        press(b'\t', 'Earthrise')
        press(b'x', 'Reading list · Saved')
        reopened = press(b'\r', 'o original')
        assert reopened.splitlines()[2:6] == passage, reopened
        end = press(b'\x1b[F', 'ORIGINAL')
        assert tracking in ''.join(end.split()), end
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(library)), closing(feed.connect()) as db:
        feed.imported(db, other + '\tRevised edition')
    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Daily project brief')
        press(b'\t', 'Earthrise')
        saved = press(b'x', 'Reading list · Saved')
        if 'Link only' not in saved:
            press(b'j', 'Link only')
        link = press(b'\r', 'LINK ONLY')
        assert other in ''.join(link.split()), link
    print(f'PASS {width}×{height} · shared Earthrise position, distinct links and non-tracking editions')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for columns, rows in [(34, 18), (95, 28)]:
            check(Path(tmp) / str(columns), columns, rows)
            check_tracking(Path(tmp) / f'tracking-{columns}', columns, rows)
