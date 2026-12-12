"""Render controlled brief snapshots in the real reader. No collection or network."""
import json
import os
from pathlib import Path
import runpy
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PTY = runpy.run_path(str(ROOT / 'desktop/test/snake-card.py'))
EARTH = 'https://science.nasa.gov/resource/apollo-8s-iconic-earthrise/'
NEW = 'https://example.org/fresh'
SNAPSHOT = """
import childProcess from 'node:child_process';
import {readFileSync} from 'node:fs';
import {syncBuiltinESMExports} from 'node:module';
const run = childProcess.execFile;
childProcess.execFile = function (file, args, options, done) {
  if (args.includes('list') && args.some(value => value.endsWith('/feed.py'))) {
    return run(file, args, options, (err, stdout, stderr) => {
      const overlay = JSON.parse(readFileSync(process.env.SIDEWORK_DATA_DIR + '/snapshot.json'));
      done(err, JSON.stringify({...JSON.parse(stdout), ...overlay}), stderr);
    });
  }
  return run(...arguments);
};
syncBuiltinESMExports();
"""
quiet = dict(id='q', topic='valley', name='Valley', status='ready', finished=1_797_000_000,
             count=0, new_count=0, new_urls=[])
arrival = dict(quiet, id='a', topic='river', name='River', count=1, new_count=1, new_urls=[NEW])
failed = dict(quiet, id='f', topic='forest', name='Forest', status='failed',
              last_good=dict(quiet, finished=1_796_000_000), new_count=None, new_urls=None)
featured = dict(url=EARTH, title='Earthrise', saved=1, is_read=1)
fresh = dict(url=NEW, title='New stream gauge', saved=0, is_read=0)


def example(library, width, height, briefs, articles):
    library.mkdir()
    hook = library / 'snapshot.mjs'
    hook.write_text(SNAPSHOT)
    (library / 'snapshot.json').write_text(json.dumps(dict(briefs=briefs, articles=articles)))
    with patch.dict(os.environ, NODE_OPTIONS='--import=' + hook.as_uri()), \
            PTY['terminal'](ROOT, library, width, height) as fd:
        PTY['read_frame'](fd, width, height, lambda s: 'Daily project brief' in s)
        os.write(fd, b'\t')
        return PTY['read_frame'](fd, width, height, lambda s: 'Reading list' in s)


def tight_preview(folder, width, height):
    interrupted = dict(failed, id='i', topic='coast', name='Coast', status='interrupted')
    frame = example(folder, width, height, [quiet, interrupted, failed, arrival], [featured, fresh])
    for hint in ('Latest', 'Interrupted', 'Failed', '› ★✓ Apollo', 'Included', '↵ read'):
        assert hint in frame, frame
    if height >= 18:
        for hint in ('On December', 'NASA/Bill Anders', fresh['title']):
            assert hint in frame, frame
    print(f'PASS {width}×{height} · selected preview keeps both outstanding results')


def check(root, width, height):
    mixed = example(root / 'mixed', width, height, [quiet, arrival], [fresh])
    assert 'No saved articles.' not in mixed and 'Earlier' in mixed and fresh['title'] in mixed, mixed
    crowded = example(root / 'crowded', width, height, [arrival, failed], [featured, fresh])
    for label in ('1 new article', 'Failed', 'Last good', 'Apollo', 'Summary available', fresh['title']):
        assert label in crowded, crowded
    known = example(root / 'known', width, height, [dict(quiet, count=1)], [featured])
    for label in ('No new articles', '1 known', '★', 'Summary available', 'On December', 'NASA/Bill Anders'):
        assert label in known, known
    past = example(root / 'recent', width, height, [dict(quiet, last_added=arrival)], [featured, fresh])
    assert 'Earlier' in past and 'NASA/Bill Anders' in past and fresh['title'] in past, past
    empty = example(root / 'empty', width, height, [quiet], [])
    assert 'No new articles' in empty and 'No saved articles.' in empty, empty
    error = example(root / 'error', width, height, [failed], [])
    assert 'Collection failed' in error and 'No saved' not in error and 'No new' not in error, error
    invalid = example(root / 'invalid', width, height, [dict(quiet, count=-1)], [])
    assert 'Could not refresh' in invalid and 'No new' not in invalid, invalid
    print(f'PASS {width}×{height} · mixed outcomes, long receipts, known, empty, failed and invalid')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        for columns, rows in [(34, 18), (95, 28)]:
            root = Path(tmp) / str(columns)
            root.mkdir()
            check(root, columns, rows)
            tight_preview(root / 'full', columns, rows)
            tight_preview(root / 'short', columns, 14)
