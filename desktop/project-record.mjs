import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';

const observationsURL = new URL('../spikes/project-example/observations.json', import.meta.url);
const traceURL = new URL('../spikes/archil/live-composition.json', import.meta.url);

// Only pair the recorded stdout with the exact local bytes staged for that replay.
export function readProjectRecord() {
  const trace = JSON.parse(readFileSync(traceURL, 'utf8'));
  const replay = trace.calls.find(call => call.role === 'replay' && call.exit === 0);
  const bytes = readFileSync(observationsURL);
  const digest = createHash('sha256').update(bytes).digest('hex');
  if (digest !== replay?.output.pinned['observations.json']) {
    throw new Error('The local source snapshot does not match the recorded replay.');
  }

  const observations = JSON.parse(bytes);
  const [before, after] = replay.output.policies.map((python, i) => ({
    python: python.join(' + '),
    django: replay.output.eligible[i].join(', '),
  }));
  const newPin = replay.output.eligible[1].find(pin => !replay.output.eligible[0].includes(pin));
  const added = observations.releases.find(release => release.django === newPin);
  const previous = observations.releases.find(release => release.django === replay.output.eligible[0][0]);
  if (!added || !previous) throw new Error('The snapshot is missing the release evidence for this replay.');

  return {
    before, after, added, previous, digest, observed: observations.observed_on,
    returned: replay.returned.slice(0, 19).replace('T', ' ') + ' UTC',
  };
}
