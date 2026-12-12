"""Check the original link, rendered text and list focus with collection and opening disabled."""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
reader = runpy.run_path(str(ROOT / 'desktop/test/reader-contents.py'))
briefs = runpy.run_path(str(ROOT / 'desktop/test/reader-briefs.py'))
feed = runpy.run_path(str(ROOT / 'desktop/test/reader-return.py'))['feed']
EARTH = briefs['EARTH']


@contextmanager
def explore(folder, w, h, hook=reader['HOOK']):
    folder.mkdir(exist_ok=True)
    preloads = []
    for index, source in enumerate(hook if isinstance(hook, list) else [hook]):
        script = folder / f'guard-{index}.mjs'
        script.write_text(source)
        preloads.append('--import=' + script.as_uri())
    with patch.dict(os.environ, NODE_OPTIONS=' '.join(preloads)), \
            reader['PTY']['terminal'](ROOT, folder, w, h) as fd:
        def press(key, text):
            if key:
                os.write(fd, key)
            return reader['PTY']['read_frame'](fd, w, h, lambda frame: text in frame)
        press(b'', 'h handoffs' if h == 9 else 'Daily project brief')
        press(b'\t', 't topics' if h == 9 else 'Reading list')
        yield press


def short_list(folder, w, h):
    with explore(folder, w, h) as press:
        press(b'j', 'Why stars')
        listing = press(b'k', '› Apollo')
        saved = press(b's', 'Reading state saved.')
        assert '› ★ Apollo' in saved and 'o original' in saved, saved
        for part in ('Reading list · Inbox', 'o original', 'd dismiss', 't topics'):
            assert part in listing, listing
        current = press(b'x', 'Reading list · Saved')
        assert '› ★ Apollo' in current, current
        opened = press(b'o', 'Opened original.')
        assert '› ★ Apollo' in opened and (folder / 'opened').read_text() == EARTH, opened
        press(b'd', 'Dismissed · x cycles lists')
        press(b'x', 'Reading list · Read')
        hidden = press(b'x', 'Reading list · Dismissed')
        assert 'Apollo' in hidden and 'd restore' in hidden, hidden
        press(b'd', 'Reading state saved.')
        restored = press(b'x', 'Reading list · Inbox')
        assert 'Apollo' in restored, restored
        choices = press(b't', 'Followed interests')
        assert 'daily' in choices and 't back' in choices, choices
        press(b't', 'Reading list · Inbox')
    print(f'PASS {w}×{h} · visible selection during save, open, dismiss, restore and topic switch')


def compact(folder, w, h):
    with explore(folder, w, h) as press:
        press(b'j', 'Included sample')
        listing = press(b'k', '› Apollo')
        for word in ['Unread', 'o original', 'd dismiss', 't topics']:
            assert word in listing, listing
        opened = press(b'\r', 'o original')
        assert 'Esc' in opened.splitlines()[-1], opened
        press(b'\x1b', 'Reading list')
    print(f'PASS {w}×{h} · full reading controls')


def bundled(folder, w, h):
    source = ROOT / 'desktop/articles/star-trails.html'
    paragraphs = re.findall(r'<p>(.*?)</p>', source.read_text())
    assert len(paragraphs) == 3
    with explore(folder, w, h) as press:
        press(b'j', 'Included sample')
        first = press(b'\r', 'o original')
        full = reader['capture'](press, first)[0] if re.search(r'\d+–\d+ of \d+', first) else first
        words = ' '.join(full.split())
        assert all(text in words for text in paragraphs), words
        assert 'Illustration by SideWork.' in words and 'NASA TEXT' not in words
        press(b'o', 'Opened original.')
        assert (folder / 'opened').read_text() == source.as_uri()
        assert not (folder / 'requests').exists()


def reviewed(folder, w, h):
    saved = EARTH[:-1] + '?utm_source=owner#favorite'
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(folder)), closing(feed.connect()) as db:
        subprocess.run(['node', '--input-type=module', '-e',
                        'import {saveLink} from "./desktop/library.mjs"; saveLink(process.argv[1]);',
                        saved], cwd=ROOT, check=True)
        feed.mark(db, EARTH, 'read', 'Earthrise')
        feed.follow(db, 'Clouds', 'daily', 1_797_000_000)
        receipt = feed.tick(db, 1_797_000_000, lambda topic: {
            'topic': topic, 'articles': [{'url': EARTH, 'title': 'Earthrise'}]})
        assert receipt['status'] == 'ready'
    with explore(folder, w, h) as press:
        listing = press(b'x', 'Reading list · Saved')
        assert listing.count('Apollo 8’s') == 1, listing
        press(b'\r', 'SIDEWORK SUMMARY')
        press(b'o', 'Opened original.')
        assert (folder / 'opened').read_text() == saved, listing
        end = press(b'\x1b[F', 'ORIGINAL')
        assert saved in ''.join(end.split()), end
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(folder)), closing(feed.connect()) as db:
        assert [r['url'] for r in feed.show(db)['articles']] == [EARTH]


def focus(folder, w, h):
    first = 'https://example.org/z#mine'
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(folder)), closing(feed.connect()) as db:
        feed.imported(db, first + '\tChosen stream')
        with explore(folder, w, h) as press:
            press(b'x', '› ★ Chosen stream')
            press(b'\t', 'Daily project brief')
            feed.imported(db, 'https://example.org/a#recent\tLater stream')
            after = press(b'\t', 'Later stream')
            assert '› ★ Chosen stream' in after, after
            press(b'o', 'Opened original.')
            assert (folder / 'opened').read_text() == first


def filters(folder, w, h):
    folder.mkdir()
    sample = dict(briefs=[briefs['arrival']], articles=[briefs['fresh']])
    (folder / 'snapshot.json').write_text(json.dumps(sample))
    with explore(folder, w, h, briefs['SNAPSHOT']) as press:
        for name in ['Saved', 'Read', 'Dismissed']:
            frame = press(b'x', 'Reading list · ' + name)
            assert 'i Inbox · 1 new article' in frame and 'New stream gauge' not in frame, frame
        inbox = press(b'i', 'Reading list · Inbox')
        assert 'New stream gauge' in inbox, inbox


def long_link(folder, w, h):
    url = 'https://example.org/paper?edition=' + 'r' * 2400 + '#verified'
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(folder)), closing(feed.connect()) as db:
        feed.imported(db, url)
    with explore(folder, w, h) as press:
        press(b'x', 'Link only')
        frame = press(b'\r', 'o original')
        assert 'LINK ONLY' in frame and 'example.org' in frame, frame
        press(b'o', 'Opened original.')
        assert (folder / 'opened').read_text() == url


def wide_characters(folder, w, h):
    title = '生態環境から気候変動までたどる物語' * 8 + '末尾'
    url = 'https://example.org/' + '月世界' * 36 + '#終わり'
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(folder)), closing(feed.connect()) as db:
        feed.imported(db, url + '\t' + title)
    with explore(folder, w, h) as press:
        press(b'x', 'Link only')
        first = press(b'\r', 'o original')
        text = reader['capture'](press, first)[0] if ' of ' in first else first
        joined = ''.join(text.split())
        assert title in joined and url in joined, text


if __name__ == '__main__':
    errors = []
    with TemporaryDirectory() as tmp:
        for w in (31, 34):
            short_list(Path(tmp) / f'short-{w}', w, 9)
        for w in (31, 32, 33, 34):
            compact(Path(tmp) / f'compact-{w}', w, 12)
        for w, h in [(34, 18), (95, 28)]:
            for check in [bundled, reviewed, focus, filters, long_link, wide_characters]:
                try:
                    check(Path(tmp) / f'{check.__name__}-{w}', w, h)
                    print(f'PASS {w}×{h} · {check.__name__}')
                except AssertionError as reason:
                    print(f'FAIL {w}×{h} · {check.__name__}', reason)
                    errors.append((w, check.__name__))
    assert not errors, errors
