"""An offline, single-use summary worker keyed by both inputs. No title-only fallbacks."""
import json
from hashlib import sha256
from pathlib import Path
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
