"""Save and page through a complete approved article offline. All network calls are intercepted."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PTY = runpy.run_path(str(ROOT / 'desktop/test/snake-card.py'))
META = json.loads((ROOT / 'desktop/articles/mutnovsky.json').read_text())
URL = META['url']
HOOK = """
import {appendFileSync, readFileSync, writeFileSync} from 'node:fs';
import {syncBuiltinESMExports} from 'node:module';
import childProcess from 'node:child_process';
const library = process.env.SIDEWORK_DATA_DIR + '/';
const localFetch = globalThis.fetch;
globalThis.fetch = async (endpoint, options) => {
  if (typeof endpoint === 'string' && endpoint.startsWith('data:')) return localFetch(endpoint, options);
  appendFileSync(library + 'requests', JSON.stringify([endpoint, JSON.parse(options.body).params]) + '\\n');
  return new Response(readFileSync(library + 'reply'));
};
const run = childProcess.execFile;
childProcess.execFile = function (program, ...args) {
  if (args[0]?.some(value => String(value).endsWith('/article-summary.py'))) {
    appendFileSync(library + 'workers', 'summary\\n');
    const done = args.pop();
    return run(program, ...args, (...result) => setTimeout(() => done(...result), 250));
  }
  if (program === '/usr/bin/open' || program === 'xdg-open') {
    writeFileSync(library + 'opened', args[0].at(-1));
    return run('/usr/bin/true', [], args.at(-1));
  }
  return run(program, ...args);
};
syncBuiltinESMExports();
"""


def sample_body():
    return [f'The mountain has a summit numbered {i}. ' +
            'Snow on the ridge reflects sunlight. ' * 5 + f'End of paragraph {i}.' for i in range(1, 6)]


def stage(directory, receipt=None):
    target = directory / 'app'
    folder = target / 'desktop'
    folder.mkdir(parents=True)
    for source in (ROOT / 'desktop').glob('*.mjs'):
        shutil.copyfile(source, folder / source.name)
    for source in (ROOT / 'desktop').glob('*.py'):
        shutil.copyfile(source, folder / source.name)
    for name in ('desktop/node_modules', 'desktop/receipts', 's3jobs', 'runtime', 'apps', 'spikes'):
        (target / name).symlink_to(ROOT / name, target_is_directory=True)
    shutil.copytree(ROOT / 'desktop/articles', folder / 'articles')
    if receipt:
        return target, receipt.read_bytes(), META['bodyHash']
    # The temporary build accepts our own five paragraphs. Production keeps its reviewed digest.
    body = sample_body()
    digest = sha256('\n\n'.join(body).encode()).hexdigest()
    (folder / 'articles/mutnovsky.json').write_text(json.dumps(dict(META, bodyHash=digest)))
    text = '\n\n'.join([f'# Mutnovsky Volcano - NASA Science\nURL: {URL}\nAuthor: NASA Earth Observatory',
                        *body, '### References & Resources'])
    envelope = dict(jsonrpc='2.0', id=3, result=dict(content=[dict(type='text', text=text)]))
    return target, ('event: message\ndata: ' + json.dumps(envelope) + '\n\n').encode(), digest


def capture(press, frame):
    rows = {}
    while True:
        first, last, total = map(int, re.search(r'(\d+)–(\d+) of (\d+)', frame).groups())
        for number, text in enumerate(frame.splitlines()[2:-3], first):
            assert rows.setdefault(number, text) == text, number
        if last == total:
            assert len(rows) == total
            return '\n'.join(rows.values()), frame
        frame = press(b'\x1b[6~', 'o original')


def check(app, library, width, height, reply, digest, missing_image):
    library.mkdir()
    hook = library / 'offline.mjs'
    hook.write_text(HOOK)
    (library / 'reply').write_bytes(reply)
    anchor = URL + '#reading'
    if missing_image:
        (app / 'desktop/articles/mutnovsky.png').unlink()

    def press(key, text):
        if key:
            os.write(fd, key)
        return PTY['read_frame'](fd, width, height, lambda frame: text in frame)

    with patch.dict(os.environ, NODE_OPTIONS='--import=' + hook.as_uri()):
        with PTY['terminal'](app, library, width, height) as fd:
            press(b'', 'Daily project brief')
            press(b'\t', 'Earthrise')
            press(b'a', 'Save reading links')
            press(b'\x1b[200~' + anchor.encode() + b'\x1b[201~', '#reading')
            added = press(b'\r', 'Reading list · Saved')
            assert all(word in added for word in ('Just added', 'Link only', 'Unread', 'f ', 'Exa')), added
            assert not (library / 'requests').exists()
            saved = press(b'f', 'Contents saved')
            assert 'Unread' in saved and '★' in saved and 'Mutnovsky Volcano' in saved, saved
            record = library / 'articles' / (digest + '.json')
            assert (record.stat().st_mode & 0o077) == 0
            body = json.loads(record.read_text())['body']
            assert sha256('\n\n'.join(body).encode()).hexdigest() == digest
            assert 'm ' in saved and 'summary' in saved.lower(), saved
            pending = press(b'm', 'Summary pending')
            assert 'Contents saved' in pending and 'Unread' in pending, pending
            ready = press(b'', 'Summary available')
            assert 'Local' in ready and 'Unread' in ready, ready
            [summary] = list(record.parent.glob('*.summary.json'))
            result = json.loads(summary.read_text())
            assert result['algorithmHash'] == sha256((app / 'desktop/article-summary.py').read_bytes()).hexdigest()
            assert result['bodyHash'] == digest and result['source'] == URL and result['origin'] == 'Local'
            assert body[0].startswith(result['extracts'][0]) and body[-1].endswith(result['extracts'][1])
            stamp = summary.stat().st_mtime_ns
            os.write(fd, b'm')
            time.sleep(.15)  # Enter must come from a separate key event.
            start = press(b'\r', 'o original')
            story, end = capture(press, start)
            page = ' '.join(story.split())
            assert 'LOCAL EXTRACT' in page
            for text in (*body, *result['extracts'], META['publisher'], META['byline'], META['alt'], META['credit']):
                assert text in page, 'A passage or credit is missing from the rendered pages'
            assert ('unavailable. ' + META['alt'] in page) == missing_image
            assert anchor in ''.join(page.split())
            press(b'o', 'Opened original.')
            assert (library / 'opened').read_text() == anchor
            press(b'\t', 'Daily project brief')
            back = press(b'\t', 'o original')
            assert back.splitlines()[2:-3] == end.splitlines()[2:-3]
            press(b'\x1b', '✓')
        with PTY['terminal'](app, library, width, height) as fd:
            press(b'', 'Daily project brief')
            press(b'\t', 'Earthrise')
            listing = press(b'x', 'Reading list · Saved')
            assert 'Contents saved' in listing and 'Read' in listing and 'Unread' not in listing, listing
            assert 'Summary available' in listing, listing
            reopened = press(b'\r', 'o original')
            assert reopened.splitlines()[2:-3] == end.splitlines()[2:-3], reopened
    assert (library / 'workers').read_text().splitlines() == ['summary']
    assert summary.stat().st_mtime_ns == stamp
    assert [json.loads(line) for line in (library / 'requests').read_text().splitlines()] == [
        ['https://mcp.exa.ai/mcp', {'name': 'web_fetch_exa', 'arguments': {'urls': [URL], 'maxCharacters': 20000}}]]
    worker = app / 'desktop/article-summary.py'
    original = worker.read_bytes()
    try:
        worker.write_text('raise SystemExit("private worker detail")\n')
        with patch.dict(os.environ, NODE_OPTIONS='--import=' + hook.as_uri()), \
                PTY['terminal'](app, library, width, height) as fd:
            press(b'', 'Daily project brief')
            press(b'\t', 'Earthrise')
            changed = press(b'x', 'Reading list · Saved')
            assert 'Summary available' not in changed, changed
            failed = press(b'm', 'No summary')
            assert 'Contents saved' in failed and 'private' not in failed, failed
            press(b'\r', 'o original')
            read = press(b'\x1b[H', 'NASA TEXT')
            assert 'EXTRACT' not in read and 'Mutnovsky Volcano' in read, read
    finally:
        worker.write_bytes(original)
    assert summary.stat().st_mtime_ns == stamp
    assert len((library / 'requests').read_text().splitlines()) == 1
    print(f'PASS {width}×{height} · all five displayed paragraphs, byline, credit, exact original, '
          f'one intercepted fetch, one local summary, cached restart, failed-worker fallback, missing image={missing_image}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--receipt', type=Path, help='Replay an existing exact Exa response offline')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        application, response, version = stage(root, args.receipt)
        for columns, rows in [(95, 28), (34, 18)]:
            check(application, root / str(columns), columns, rows, response, version, columns == 34)
