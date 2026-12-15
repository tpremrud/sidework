"""Treat navigation, form entry and pasted strings as separate from deliberate actions."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import select
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
helpers = runpy.run_path(str(ROOT / 'desktop/test/reader-return.py'))
feed, PTY = (helpers[name] for name in ('feed', 'PTY'))
offline = runpy.run_path(str(ROOT / 'desktop/test/reader-contents.py'))
ENTER = b'\x1b[13u'
DOWN = b'\x1b[B'


def paste(text):
    return b'\x1b[200~' + text + b'\x1b[201~'


def check(library, width, height, case):
    library.mkdir()
    hook = library / 'guard.mjs'
    hook.write_text(offline['HOOK'])
    (library / 'reply').write_text('{}')
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(library), SIDEWORK_FEED_BACKEND='disabled',
                    NODE_OPTIONS='--import=' + hook.as_uri()), closing(feed.connect()) as db:
        feed.imported(db, offline['URL'] + '\nhttps://z.example.org/story\tRainfall')
        with PTY['terminal'](ROOT, library, width, height) as fd:
            def press(key, text):
                if key:
                    os.write(fd, key)
                return PTY['read_frame'](fd, width, height, lambda frame: text in frame)

            press(b'', 'Daily project brief')
            press(b'\t', 'Reading list')
            if case.startswith('topic'):
                press(b't', 'Followed interests')
                if case == 'topic-entry':
                    os.write(fd, b'a' + ENTER)
                elif case == 'topic-down':
                    os.write(fd, DOWN + ENTER)
                elif case == 'topic-cancel':
                    press(b'a', 'Follow a topic')
                    press(paste(b'Rainfall'), 'Rainfall')
                    os.write(fd, b'\x1b' + ENTER)
                else:
                    os.write(fd, paste(b'f'))
            elif case == 'reader-paste':
                press(b'\r', 'SIDEWORK SUMMARY')
                os.write(fd, paste(b'o'))
            else:
                press(b'x', 'Reading list · Saved')
                if case == 'link-entry':
                    os.write(fd, b'a' + ENTER)
                elif case == 'link-down':
                    os.write(fd, DOWN + ENTER)
                elif case == 'link-open':
                    os.write(fd, DOWN + b'\x1b[111u')
                elif case == 'link-fetch':
                    os.write(fd, DOWN + b'\x1b[102u')
                elif case == 'link-paste':
                    os.write(fd, paste(b'f'))
                elif case == 'link-cancel':
                    press(b'a', 'Save reading links')
                    press(paste(b'https://example.org/unwanted'), 'unwanted')
                    os.write(fd, b'\x1b' + ENTER)
                else:
                    raise AssertionError(case)
            # Drain wide repaints before sending Esc so it cannot coalesce with the final q.
            deadline = time.monotonic() + .65
            while time.monotonic() < deadline:
                if select.select([fd], [], [], .05)[0]:
                    os.read(fd, 65536)
            state = feed.show(db)
            assert not state['topics'], (case, state['topics'])
            links = [row for row in state['articles'] if 'earthrise' not in row['url']]
            assert len(links) == 2, (case, links)
            assert not any(row['is_read'] for row in links), case
            assert not (library / 'opened').exists(), case + ' opened a browser'
            assert not (library / 'requests').exists(), case + ' sent an unexpected fetch'
            # Leave any still-active editor before the harness quits.
            os.write(fd, b'\x1b')
            while select.select([fd], [], [], .15)[0]:
                os.read(fd, 65536)
    print(f'PASS {width}×{height} · {case}')


CASES = ['topic-entry', 'topic-down', 'topic-cancel', 'topic-paste', 'link-entry', 'link-down',
         'link-open', 'link-fetch', 'link-paste', 'link-cancel', 'reader-paste']


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for columns, rows in [(34, 18), (95, 28)]:
            for name in CASES:
                check(Path(tmp) / f'{columns}-{name}', columns, rows, name)
