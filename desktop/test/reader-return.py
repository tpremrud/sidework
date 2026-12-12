"""Verify the visible passage, not just the Read flag, in two fresh Ink processes."""
import os
from pathlib import Path
import runpy
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PTY = runpy.run_path(str(ROOT / 'desktop/test/snake-card.py'))


def check_return(library, width, height):
    def press(key, expected):
        if key:
            os.write(fd, key)
        return PTY['read_frame'](fd, width, height, lambda frame: expected in ' '.join(frame.split()))

    def page(frame):
        return frame.splitlines()[2:-3]

    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Projects')
        press(b'\t', 'Earthrise')
        press(b'\r', 'SIDEWORK SUMMARY')
        at_end = page(press(b'\x1b[F', 'under the clouds'))
        assert 'ORIGINAL' in ''.join(at_end)
        press(b'\t', 'Daily project brief')
        returned = page(press(b'\t', 'o original'))
        assert returned == at_end, (at_end, returned)
    with PTY['terminal'](ROOT, library, width, height) as fd:
        press(b'', 'Projects')
        press(b'\t', 'Earthrise')
        reopened = page(press(b'\r', 'o original'))
        assert reopened == at_end, (at_end, reopened)
        press(b'\x1b[H', 'SIDEWORK SUMMARY')
        press(b'\x1b', 'Reading list')
        press(b'\r', 'SIDEWORK SUMMARY')
    print(f'PASS {width}×{height} · Tab, relaunch, Home, reopen')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for columns, rows in [(34, 18), (95, 28)]:
            check_return(Path(tmp) / str(columns), columns, rows)
