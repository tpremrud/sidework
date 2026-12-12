"""Release text, summary and original-browser callbacks after navigation. No external requests."""
from contextlib import closing
import json
import os
from pathlib import Path
import runpy
import select
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

tests = Path(__file__).resolve().parent
shelf = runpy.run_path(str(tests / 'reader-shelf.py'))
feed, reader = shelf['feed'], shelf['reader']
LATE = """
import {existsSync} from 'node:fs';
async function waitForFile(name) {
  const deadline = Date.now() + 12000;
  while (!existsSync(library + name) && Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 25));
  }
}
const get = globalThis.fetch;
globalThis.fetch = async (...args) => {
  if (args[0] !== 'https://mcp.exa.ai/mcp') return get(...args);
  await waitForFile('text');
  const response = await get(...args);
  return existsSync(library + 'limited') ? new Response('', {status: 429}) : response;
};
const execute = childProcess.execFile;
childProcess.execFile = function(program, args, ...rest) {
  if (args.some(a => a.endsWith('/article-summary.py'))) {
    void waitForFile('summary').then(() => execute(program, args, ...rest));
    return;
  }
  if (program === '/usr/bin/open' || program === 'xdg-open') {
    writeFileSync(library + 'attempted', args.at(-1));
    void waitForFile('release').then(() => run('/usr/bin/false', [], rest.at(-1)));
    return;
  }
  return execute(program, args, ...rest);
};
syncBuiltinESMExports();
"""


def check(root, width, height, limited, arrivals=False):
    app, response, _ = reader['stage'](root)
    data = root / 'library'
    data.mkdir()
    script = root / 'intercept.mjs'
    script.write_text(reader['HOOK'] + LATE)
    preload = '--import=' + script.as_uri()
    if arrivals:
        capture = root / 'receipts.mjs'
        capture.write_text(shelf['briefs']['SNAPSHOT'])
        preload += ' --import=' + capture.as_uri()
        (data / 'snapshot.json').write_text('{}')
    (data / 'reply').write_bytes(response)
    if limited:
        (data / 'limited').touch()
    anchor = reader['URL'] + '#reading'
    with patch.dict(os.environ, SIDEWORK_DATA_DIR=str(data), NODE_OPTIONS=preload), \
            closing(feed.connect()) as db:
        feed.imported(db, anchor + '\nhttps://z.example.org/river\tRiver')
        with reader['PTY']['terminal'](app, data, width, height) as fd:
            def press(key, text):
                if key:
                    os.write(fd, key)
                return reader['PTY']['read_frame'](fd, width, height, lambda f: text in f)

            def finish(name, label, original):
                press(b'\t', 'Daily project brief')
                if arrivals:
                    arrival = dict(shelf['briefs']['arrival'], id=name)
                    (data / 'snapshot.json').write_text(json.dumps(dict(briefs=[arrival])))
                    first = press(b'\t', '1 new article')
                    assert first.splitlines()[2:-3] == original.splitlines()[2:-3]
                (data / name).touch()
                ready = press(b'' if arrivals else b'\t', label)
                assert ready.splitlines()[2:-3] == original.splitlines()[2:-3]
                if arrivals:
                    badge = ready if '1 new article' in ready else press(b'', '1 new article')
                    assert badge.splitlines()[2:-3] == original.splitlines()[2:-3]

            press(b'', 'Daily project brief')
            press(b'\t', 'Reading list')
            press(b'x', 'Mutnovsky')
            press(b'f', 'Getting text')
            if limited:
                if arrivals:
                    page = press(b'\r', 'LINK ONLY')
                    finish('text', 'Exa limit', page)
                    press(b'\x1b', 'Exa limit')
                else:
                    (data / 'text').touch()
                    press(b'', 'Exa limit')
                os.write(fd, b'o')
                deadline = time.monotonic() + 3
                while not (data / 'attempted').exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                assert (data / 'attempted').read_text() == anchor
                press(b'j', '› ★ River')
                (data / 'release').touch()
                until = time.monotonic() + .45
                while time.monotonic() < until:
                    if select.select([fd], [], [], .05)[0]:
                        assert b'Could not open' not in os.read(fd, 65536)
                press(b'k', 'Exa limit')
                press(b'o', 'Could not open original.')
                press(b'f', 'Exa limit')
            else:
                page = press(b'\r', 'LINK ONLY')
                finish('text', 'Text ready', page)
                press(b'\x1b', 'Contents saved')
                press(b'm', 'Summary pending')
                page = press(b'\r', 'NASA TEXT')
                finish('summary', 'Summary ready', page)
                press(b'\x1b', 'Summary available')
                press(b'\r', 'LOCAL EXTRACT')
                assert (data / 'workers').read_text().splitlines() == ['summary']
    assert len((data / 'requests').read_text().splitlines()) == 1
    print(f'PASS {width}×{height} · delayed reader responses, limited={limited}, arrivals={arrivals}')


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        for w, h in [(34, 18), (95, 28)]:
            for failed, arriving in [(False, False), (True, False), (False, True), (True, True)]:
                check(Path(tmp) / f'{w}-{failed}-{arriving}', w, h, failed, arriving)
