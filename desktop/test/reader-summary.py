"""An offline, single-use summary worker keyed by both inputs. No title-only fallbacks."""
import json
from hashlib import sha256
from pathlib import Path
import os
import runpy
import shutil
import subprocess
import sys
import tempfile

WORKER = Path(__file__).resolve().parents[1] / 'article-summary.py'
URL = 'https://example.org/test'
BODY = ['Ice covers the ridge. A second sentence.', 'The summit is rocky.', 'Two rivers meet.',
        'An elevated trail leads there.', 'Light fades. The valley is dark.']
DIGEST = sha256('\n\n'.join(BODY).encode()).hexdigest()

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    worker = root / WORKER.name
    shutil.copyfile(WORKER, worker)
    source = root / (DIGEST + '.json')
    algorithm = sha256(worker.read_bytes()).hexdigest()
    output = root / f'{DIGEST}.{algorithm}.summary.json'

    def run(ok=True):
        p = subprocess.run([sys.executable, '-I', '-S', '-B', str(worker), str(root), URL, DIGEST],
                           capture_output=True, text=True, timeout=4)
        assert (p.returncode == 0) == ok, (p.stdout, p.stderr)
        if ok:
            return json.loads(p.stdout)
        assert not output.exists() and 'private' not in p.stderr + p.stdout

    run(False)
    for data in ({'title': 'private'}, {'url': URL, 'body': ['private']},
                 {'url': 'https://example.org/private', 'body': BODY}):
        source.write_text(json.dumps(data))
        run(False)
    source.write_text(json.dumps({'url': URL, 'body': BODY}))
    assert run()['outcome'] == 'created'
    data = json.loads(output.read_bytes())
    assert data['source'] == URL and data['bodyHash'] == DIGEST and data['algorithmHash'] == algorithm
    assert data['extracts'] == ['Ice covers the ridge.', 'The valley is dark.']
    assert data['origin'] == 'Local' and data['method'] == 'opening-and-closing'
    assert output.stat().st_mode & 0o077 == 0
    previous = output.stat().st_mtime_ns
    assert run()['outcome'] == 'cached' and output.stat().st_mtime_ns == previous
    output.write_text('private')
    assert run()['outcome'] == 'created'
    assert json.loads(output.read_bytes())['extracts'] == data['extracts']
    worker.write_bytes(worker.read_bytes() + b'\n')
    assert run()['outcome'] == 'created'
    assert len(list(root.glob('*.summary.json'))) == 2
print('PASS · missing, title only, changed body, wrong source, exact extract, cached, repair, changed worker')

# Check both sides of the same cache with an authored article in a disposable build.
with tempfile.TemporaryDirectory() as tmp:
    fixture = runpy.run_path(str(WORKER.parent / 'test/reader-contents.py'))
    app, _, digest = fixture['stage'](Path(tmp))
    articles = Path(tmp) / 'articles'
    articles.mkdir()
    body = fixture['sample_body']()
    (articles / (digest + '.json')).write_text(json.dumps(dict(url=fixture['URL'], body=body)))

    def request():
        return subprocess.run(['node', '--input-type=module', '-e', """
            import {mutnovsky} from './desktop/article.mjs';
            import {storedContents} from './desktop/article-store.mjs';
            import {summarize} from './desktop/article-summary.mjs';
            const reading = storedContents(mutnovsky.url);
            if (reading.summary) throw new Error('Invalid cache shown');
            const repaired = await summarize(reading);
            if (repaired.origin !== 'Local') throw new Error('Wrong source');
        """], cwd=app, env=dict(os.environ, SIDEWORK_DATA_DIR=tmp),
            capture_output=True, text=True, timeout=8)

    assert request().returncode == 0
    [cached] = list(articles.glob('*.summary.json'))
    valid = json.loads(cached.read_text())
    long = [body[0], body[-1]]
    assert len(long[0]) + len(long[1]) > 400
    failures = []
    for case, bad in [
        ('foreign', dict(valid, origin='Archil')),
        ('oversize', dict(valid, padding=' ' * 8192)),
        ('too long', dict(valid, extracts=long, extractHash=sha256('\n'.join(long).encode()).hexdigest())),
        ('malformed', dict(valid, extracts={s: 0 for s in valid['extracts']})),
    ]:
        cached.write_text(json.dumps(bad))
        if request().returncode or json.loads(cached.read_text())['extracts'] != valid['extracts']:
            failures.append(case)
    assert not failures, failures
print('PASS · foreign, oversized, long and malformed cached extracts rejected and repaired locally')
