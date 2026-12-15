"""Check first visible frames and immediate keys during delayed local list refreshes."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
helpers = runpy.run_path(str(ROOT / 'desktop/test/reader-return.py'))
feed, PTY = (helpers[name] for name in ('feed', 'PTY'))

DELAY = """
import childProcess from 'node:child_process';
import {syncBuiltinESMExports} from 'node:module';
const run = childProcess.execFile;
let calls = 0;
childProcess.execFile = function (file, args, options, done) {
  if (args.includes('list') && args.some(value => value.endsWith('/feed.py')) && calls++ > 0) {
    return run(file, args, options, (...result) => setTimeout(() => done(...result), 550));
  }
  return run(file, args, options, done);
};
syncBuiltinESMExports();
"""


def check(library, width, height, action):
    library.mkdir()
    hook = library / 'delay.mjs'
    hook.write_text(DELAY)
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(library), SIDEWORK_FEED_BACKEND='disabled',
                    NODE_OPTIONS='--import=' + hook.as_uri()):
        with closing(feed.connect()) as db:
            feed.follow(db, 'Search', 'daily', int(time.time()))
            feed.imported(db, 'https://example.org/water\tPayments news')
        with PTY['terminal'](ROOT, library, width, height) as fd:
            def press(key, text):
                if key:
                    os.write(fd, key)
                return PTY['read_frame'](fd, width, height, lambda frame: text in frame)

            press(b'', 'Daily project brief')
            press(b'\t', 'Payments news')
            if action == 'return':
                press(b'\t', 'Daily project brief')
                with closing(feed.connect()) as db:
                    feed.mark(db, 'https://example.org/water', 'dismiss')
                first = press(b'\t', 'Reading list')
                assert 'Payments news' not in first, first
            elif action == 'follow':
                press(b't', 'Followed interests')
                press(b'\r', 'Following Search')
                press(b'j', '› Payments')
                press(b'e', 'Follow a topic')
                press(b'\x1b', 'Followed interests')
            elif action == 'dismiss':
                press(b'j', '› Why stars')
                press(b'j', 'Payments news')
                first = press(b'd', 'Dismissed')
                assert 'Payments news' not in first, first
                assert 'Dismissed · x cycles lists' in first, first
                for name in ['Saved', 'Read', 'Dismissed']:
                    listing = press(b'x', 'Reading list · ' + name)
                    assert ('Payments news' in listing) == (name == 'Dismissed'), listing
                assert 'd restore' in listing, listing
                press(b'd', 'Reading state saved.')
                inbox = press(b'x', 'Reading list · Inbox')
                assert 'Payments news' in inbox, inbox
            elif action == 'paste':
                press(b'a', 'Save reading links')
                press(b'\x1b[200~https://example.org/new\tRiver delta\x1b[201~', 'River delta')
                first = press(b'\r', 'Reading list · Saved')
                assert '› ★ River delta' in first, first
                press(b'\r', 'LINK ONLY')
                press(b'\x1b', 'Reading list')
    print(f'PASS {width}×{height} · {action} with a delayed list')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for columns, rows in [(34, 18), (95, 28)]:
            for what in ['return', 'follow', 'dismiss', 'paste']:
                check(Path(tmp) / f'{columns}-{what}', columns, rows, what)
