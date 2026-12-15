import {lstatSync} from 'node:fs';
import {join} from 'node:path';
import {dataRoot} from './job-client.mjs';
import {readSmall, sha} from './search-review-data.mjs';
import {readPair} from './search-checks-data.mjs';

const directory = 'search-checks-pairs';
const folder = join(dataRoot(), directory);
const inspect = path => lstatSync(path, {throwIfNoEntry:false});

// Only the two visible roles and the active rule can enter the disclosed packet.
// The reader independently verifies eligibility and emits these keys in sorted order.
export function pairFor({run, index, pinned}) {
  const {candidate, run_id, rule = 'target'} = run;
  if (!candidate || pinned < 0 || pinned === index) return;
  const {assignment_sha256, candidate_id, version} = candidate;
  const cases = [index, pinned].map((position, i) => {
    const row = run.rows[position];
    const {actual, expected, id, outcome, query} = candidate.rows.find(item => item.id === row.id);
    const alternatives = rule === 'accepted' ? row.alternatives ?? [] : [];
    return {actual, alternatives, expected, id, outcome, query, role:i ? 'protected' : 'regression'};
  });
  if (!['lost_win', 'new_regression'].includes(cases[0].outcome)
    || !['still_right', 'fixed_loss', 'corrected_other'].includes(cases[1].outcome)) return;
  return {assignment_sha256, candidate_id, cases, label:'Disclosed regression examples',
    rule, run_id, schema:'sidework.search-regression.v1', version};
}

function localFile(name, bytes) {
  const base = inspect(folder);
  if (!base) return false;
  const privateMode = info => info.uid === process.geteuid() && !(info.mode & 0o077);
  if (!base.isDirectory() || !privateMode(base)) throw new Error();
  const path = join(folder, name);
  const file = inspect(path);
  if (!file) return false;
  if (!file.isFile() || !privateMode(file) || file.nlink !== 1 || !readSmall(path).equals(bytes)) throw new Error();
  return true;
}

export async function verifyPair(page, signal, prior, save) {
  const packet = pairFor(page);
  if (!packet || (save && (!prior || prior.conflict || prior.local))) throw new Error('Pair unavailable');
  const bytes = await readPair(packet, page.revision, signal, save ? prior.digest : null);
  signal.throwIfAborted();
  if (!bytes) return {...prior, conflict:true, unconfirmed:true};
  const digest = sha(bytes);
  if (prior && prior.digest !== digest) throw new Error('Pair changed');
  const name = digest + '.json';
  const pair = {packet, digest, name};
  try {
    pair.local = localFile(name, bytes);
    // Readable bytes alone cannot prove a previous write was synced successfully.
    pair.saved = pair.local && (save || prior?.saved);
    pair.unconfirmed = prior?.unconfirmed;
    pair.conflict = !pair.local && (save || prior?.local || prior?.conflict);
  } catch {
    pair.conflict = true;
  }
  return pair;
}

export function pairView(add, {packet, name, digest, local, saved, conflict, unconfirmed}, labels) {
  const {cases, version, rule} = packet;
  if (local || conflict) {
    const status = saved ? 'Saved locally' : 'Local copy';
    add(conflict ? 'File unavailable' : status + ' · V' + version, 'title');
    if (unconfirmed) add('Save unconfirmed');
    add(conflict ? 'Check the file and folder. Nothing is replaced.' : 'Verified JSON · No upload');
    add('In SIDEWORK_DATA_DIR');
    add(directory + '/');
    add(name, 'label');
    add('');
  }
  add('Test pair · V' + version + (rule === 'accepted' ? ' · Accepted IDs' : ' · Target IDs'), 'title');
  add('Expected IDs disclosed', 'label');
  add('Local JSON · Not a blind test');
  for (const row of cases) {
    add((row.role === 'regression' ? 'Regression' : 'Protected') + ' · ' + row.id, 'title');
    add(row.query);
    add('Expected · ' + row.expected);
    add('Actual · ' + row.actual);
    if (row.alternatives.includes(row.actual)) add('Approved alternative', 'label');
  }
  const count = cases[0].alternatives.length + cases[1].alternatives.length;
  add(count ? count + ' approved alternatives below' : 'No alternatives included', 'label');
  for (const row of cases) {
    add(row.id + ' · ' + labels[row.outcome], 'title');
    for (const id of row.alternatives) add('Also accepted · ' + id);
  }
  add(packet.label);
  add(packet.schema);
  for (const [label, value] of [['Run', packet.run_id], ['Candidate', packet.candidate_id],
    ['Assignment', packet.assignment_sha256], ['JSON including LF', digest]]) {
    add(label + ' · SHA-256', 'label');
    add(value);
  }
  if (conflict) return ['File unavailable · Home · ↑↓'];
  return [local ? (saved ? 'Saved' : 'Local') + ' · ↑↓ PgUp/Dn · Home/End' : 'Enter save · ↑↓ PgUp/Dn End'];
}
