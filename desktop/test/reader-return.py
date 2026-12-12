"""Verify the visible passage, not just the Read flag, in two fresh Ink processes."""
from contextlib import closing
import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PTY = runpy.run_path(str(ROOT / 'desktop/test/snake-card.py'))
sys.path.insert(0, str(ROOT / 's3jobs'))
import feed


def publish(library):
    def sample(topic):
        return {'topic': topic, 'articles': [
            {'url': 'https://example.org/clouds', 'title': 'Cloud cover'},
        ]}

    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(library)), closing(feed.connect()) as db:
        now = int(time.time())
        feed.follow(db, 'Clouds', 'daily', now)
        result = feed.tick(db, now, sample)
        assert result['status'] == 'ready', result
        assert feed.tick(db, now, sample)['status'] == 'idle'
        return '1 new article' if 'new_count' in result else '1 source returned'


def check_return(library, width, height):
    def press(key, expected):
        if key:
            os.write(fd, key)
        return PTY['read_frame'](fd, width, height, lambda frame: expected in ' '.join(frame.split()))

    def page(frame):
        return frame.splitlines()[2:-3]

    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Daily project brief')
        press(b'\t', 'Earthrise')
        opening = page(press(b'\r', 'SIDEWORK SUMMARY'))
        press(b'\t\x1b[B', 'Daily project brief')
        after_burst = page(press(b'\t', 'o original'))
        assert after_burst == opening, (opening, after_burst)
        at_end = page(press(b'\x1b[F', 'under the clouds'))
        assert 'ORIGINAL' in ''.join(at_end)
        press(b'\t', 'Daily project brief')
        returned = page(press(b'\t', 'o original'))
        assert returned == at_end, (at_end, returned)
        badge = publish(library)
        delivery = press(b'', badge)
        assert page(delivery) == at_end, delivery
        assert badge in delivery.splitlines()[-3], delivery
        inbox = press(b'\x1b', 'Reading list')
        assert any(line.strip().startswith('›') and 'Apollo' in line for line in inbox.splitlines()), inbox
        assert 'Cloud cover' in inbox, inbox
        assert page(press(b'\r', 'o original')) == at_end
    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Daily project brief')
        press(b'\t', 'Earthrise')
        reopened = page(press(b'\r', 'o original'))
        assert reopened == at_end, (at_end, reopened)
        press(b'\x1b[H', 'SIDEWORK SUMMARY')
        press(b'\x1b', 'Reading list')
        press(b'\r', 'SIDEWORK SUMMARY')
    print(f'PASS {width}×{height} · Tab, controlled arrival, relaunch, Home, reopen')


def check_lost_storage(library, width, height):
    def press(key, expected):
        if key:
            os.write(fd, key)
        return PTY['read_frame'](fd, width, height, lambda frame: expected in frame)

    marks = library / 'positions'
    moved = library / 'previous'
    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Daily project brief')
        press(b'\t', 'Earthrise')
        press(b'\r', 'SIDEWORK SUMMARY')
        press(b'\x1b[F', 'ORIGINAL')
        marks.rename(moved)
        marks.symlink_to(moved, target_is_directory=True)
        opening = press(b'\x1b[H', 'Position not saved.')
        assert 'SIDEWORK SUMMARY' in opening, opening
        press(b'\x1b', 'Reading list')
        warning = press(b'\r', 'Could not load position.')
        assert 'o original' in warning, warning
        press(b'\x1b', 'Reading list')
        marks.unlink()
        moved.rename(marks)
        resumed = press(b'\r', 'ORIGINAL')
        assert 'under the clouds' in ' '.join(resumed.split()), resumed
    print(f'PASS {width}×{height} · lost storage warns, reading continues, original position survives')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for columns, rows in [(34, 18), (95, 28)]:
            check_return(Path(tmp) / str(columns), columns, rows)
            check_lost_storage(Path(tmp) / f'local-{columns}', columns, rows)
