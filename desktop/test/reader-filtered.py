"""Check the Inbox route and exact targets against controlled, ordered feed snapshots."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

tests = Path(__file__).resolve().parent
shelf = runpy.run_path(str(tests / 'reader-shelf.py'))
briefs, EARTH, explore = (shelf[key] for key in ('briefs', 'EARTH', 'explore'))
guard = [shelf['reader']['HOOK'], briefs['SNAPSHOT']]


def snapshot(root, articles, receipts):
    root.mkdir()
    (root / 'snapshot.json').write_text(json.dumps(dict(articles=articles, briefs=receipts)))


def route(root, w, h, rolled):
    spring = 'https://example.org/archive?lang=en'
    summer = 'https://example.org/archive?lang=fr'
    en = dict(briefs['arrival'], name='Spring', id='2', new_urls=[spring])
    fr = dict(briefs['arrival'], topic='solar', name='Solar updates', id='4', new_urls=[summer])
    rows = [dict(url=spring, title='English archive', fragment='spring'),
            dict(url=summer, title='French archive', fragment='summer')]
    rows += [dict(url=f'https://example.org/n/{i}', title=f'Note {i:02d}', saved=1) for i in range(1, 28)]
    receipts = [dict(briefs['quiet'], last_added=fr)] if rolled else [fr, en]
    snapshot(root, rows, receipts)
    with explore(root, w, h, guard) as press:
        press(b'x', 'Reading list · Saved')
        for i in range(2, 28):
            listing = press(b'j', f'› ★ Note {i:02d}')
        assert 'i Inbox' in listing and 'Reading list · Saved' in listing, listing
        if rolled:
            assert '0 found' in listing, listing
        listing = press(b'i', 'Reading list · Inbox')
        assert '› French archive' in listing and 'English archive' in listing, listing
        press(b'o', 'Opened original.')
        assert (root / 'opened').read_text() == summer + '#summer'
    print(f'PASS {w}×{h} · selected latest edition at depth 27, older window={rolled}')


def dismissed(root, w, h):
    snapshot(root, [dict(briefs['fresh'], dismissed=1)], [briefs['arrival']])
    with explore(root, w, h, guard) as press:
        listing = press(b'x', 'Reading list · Saved')
        assert 'i Inbox' not in listing, listing
        press(b'x', 'Reading list · Read')
        hidden = press(b'x', 'Reading list · Dismissed')
        assert 'New stream gauge' in hidden and 'i Inbox' not in hidden, hidden
    print(f'PASS {w}×{h} · no route to a dismissed article')


def restored(root, w, h, variant):
    old = EARTH[:-1] + '?utm_medium=mail#owner'
    explicit = EARTH + '?utm_source=reader#owner'
    row = dict(url=EARTH, saved=1, is_read=1, topics=['Clouds'], fragment='owner')
    if variant == 'recovered':
        row['recovered_original'] = old
        expected = old
    elif variant == 'invalid':
        row['recovered_original'] = EARTH + '?edition=different#owner'
        row['bookmark'] = 'invalid metadata'
        expected = EARTH + '#owner'
    elif variant == 'explicit':
        row['url'] = explicit.split('#')[0]
        expected = explicit
    else:
        row.update(saved=0, topics=[], fragment=None)
        expected = old
    snapshot(root, [row], [briefs['quiet']])
    (root / 'saved').mkdir()
    path = root / 'saved' / (sha256(old.encode()).hexdigest() + '.json')
    path.write_text(json.dumps(dict(url=old, savedAt='2026-12-08T00:00:00Z')))
    with explore(root, w, h, guard) as press:
        listing = press(b'x', 'Reading list · Saved')
        assert listing.count('Apollo 8’s') == 1, listing
        press(b'o', 'Opened original.')
        assert (root / 'opened').read_text() == expected
    print(f'PASS {w}×{h} · {variant} original')


def bookmarks(folder, w, h, same_page):
    first = EARTH + '?utm_medium=mail#north'
    second = (first.split('#')[0] if same_page else EARTH[:-1] + '?utm_source=list') + '#south'
    (folder / 'saved').mkdir(parents=True)
    for url, day in [(first, '12'), (second, '11')]:
        path = folder / 'saved' / (sha256(url.encode()).hexdigest() + '.json')
        path.write_text(json.dumps(dict(url=url, savedAt=f'2026-12-{day}T09:00:00Z')))
    with explore(folder, w, h) as press:
        listing = press(b'x', 'Reading list · Saved')
        assert listing.count('Apollo 8’s') == 2, listing
        press(b'o', 'Opened original.')
        assert (folder / 'opened').read_text() == first
        press(b'j', '› ★ #south')
        press(b'o', 'Opened original.')
        assert (folder / 'opened').read_text() == second
        press(b'\r', 'SIDEWORK SUMMARY')
        press(b'\x1b[F', 'ORIGINAL')
        press(b'o', 'Opened original.')
        assert (folder / 'opened').read_text() == second
        press(b'\x1b', 'Reading list · Saved')
        press(b'o', 'Opened original.')
        assert (folder / 'opened').read_text() == second
    with explore(folder, w, h) as press:
        listing = press(b'x', 'Reading list · Saved')
        assert listing.count('Apollo 8’s') == 2, listing
        opened = set()
        for index in range(2):
            if index:
                press(b'j', 'Reading list · Saved')
            page = press(b'\r', 'o original')
            assert 'under the clouds.' in ' '.join(page.split()), page
            press(b'o', 'Opened original.')
            opened.add((folder / 'opened').read_text())
            press(b'\x1b', 'Reading list · Saved')
        assert opened == {first, second}, opened
        assert not (folder / 'requests').exists()
    print(f'PASS {w}×{h} · two historical destinations with shared position, same URL={same_page}')


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        for width, height in [(34, 18), (95, 28)]:
            dismissed(Path(tmp) / f'{width}-hidden', width, height)
            for same in (False, True):
                bookmarks(Path(tmp) / f'{width}-pair-{same}', width, height, same)
            for older in (False, True):
                route(Path(tmp) / f'{width}-{older}', width, height, older)
            for mode in ['explicit', 'recovered', 'invalid', 'projected']:
                restored(Path(tmp) / f'{width}-{mode}', width, height, mode)
