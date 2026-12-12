"""Only a separate confirmation may use the final edit to a topic or a URL."""
from contextlib import closing
import json
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

tests = Path(__file__).resolve().parent
shelf = runpy.run_path(str(tests / 'reader-shelf.py'))
feed, explore = shelf['feed'], shelf['explore']
keys = runpy.run_path(str(tests / 'reader-keys.py'))
guard = shelf['reader']['HOOK'] + """
childProcess.spawn = function (program, args) {
  if (!args.includes('tick')) throw new Error('unexpected process');
  appendFileSync(library + 'wakes', JSON.stringify(args.slice(-1)) + '\\n');
  return {on() {}, unref() {}};
};
syncBuiltinESMExports();
"""
edits = [(b'Z', 'rainZ'), (b'\x7f', 'rai'), (b'\x15', ''), (b'XY', 'rainXY')]


def check(folder, w, h, topic, edit, expected):
    prefix = '' if topic else 'https://example.org/'
    confirmed = prefix + (expected or 'river')
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(folder)), closing(feed.connect()) as db:
        with explore(folder, w, h, guard) as press:
            if topic:
                press(b't', 'Followed interests')
            press(b'a', 'Follow a topic' if topic else 'Save reading links')
            press(keys['paste']((prefix + 'rain').encode()), 'rain')
            frame = press(edit + keys['ENTER'], 'SideWork')
            time.sleep(.32)
            data = feed.show(db)
            assert not data['topics'] and not data['articles'] and not (folder / 'wakes').exists(), (
                w, topic, edit, data['topics'], data['articles'])
            assert 'Enter confirm' in frame, frame
            if not expected:
                assert 'rain' not in frame and (not prefix or prefix not in frame), frame
                press(keys['paste'](confirmed.encode()), 'river')
            else:
                assert '› ' + confirmed in frame, frame
            press(keys['ENTER'], 'Following' if topic else 'Just added')
            state = feed.show(db)
            if topic:
                assert [row['name'] for row in state['topics']] == [confirmed]
                assert [json.loads(v) for v in (folder / 'wakes').read_text().splitlines()] == [[confirmed]]
            else:
                assert [row['url'] for row in state['articles']] == [confirmed]
                assert not (folder / 'wakes').exists()
            assert not (folder / 'opened').exists() and not (folder / 'requests').exists()
    print('PASS', w, 'topic' if topic else 'link', repr(edit), 'separate Enter', confirmed)


if __name__ == '__main__':
    errors = []
    with TemporaryDirectory() as tmp:
        for w, h in [(34, 18), (95, 28)]:
            for topic in [False, True]:
                for idx, (edit, result) in enumerate(edits):
                    try:
                        check(Path(tmp) / f'{w}-{topic}-{idx}', w, h, topic, edit, result)
                    except AssertionError as e:
                        errors.append((w, topic, edit))
                        print('FAIL', e)
    assert not errors, errors
