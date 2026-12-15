import {execFile, spawnSync} from 'node:child_process';
import {lstatSync, mkdirSync, mkdtempSync, readdirSync, renameSync, rmSync, writeFileSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {promisify} from 'node:util';
import {dataRoot, root, visibleText} from './job-client.mjs';
import {readSmall, sha} from './search-review-data.mjs';

const library = resolve(dataRoot());
const store = join(library, 'search-checks');
const views = join(library, 'search-checks-view');
const opened = join(library, 'search-checks-opened');
const python = process.env.SIDEWORK_PYTHON || 'python3';
const env = {PATH:process.env.PATH, LANG:'en_US.UTF-8', SIDEWORK_DATA_DIR:library};
const execute = promisify(execFile);
const digest = id => typeof id === 'string' && /^[0-9a-f]{64}$/u.test(id);
const inspect = path => lstatSync(path, {throwIfNoEntry:false});

function requireCheck(value) {
  if (!value) throw new Error('Checks unavailable');
}

// Never read a query or invoke a worker while listing Projects.
export function hasChecks() {
  try {
    return !!inspect(store)?.isDirectory()
      && readdirSync(store, {withFileTypes:true}).some(item => item.isDirectory() && digest(item.name));
  } catch {
    return false;
  }
}

async function output(args, signal, script = 'runtime/search_checks.py') {
  requireCheck(inspect(store)?.isDirectory());
  const {stdout} = await execute(python, ['-IB', join(root, script), ...args],
    {env, signal, encoding:'buffer', timeout:5000, killSignal:'SIGKILL', maxBuffer:2 * 1024 * 1024});
  return stdout;
}

async function read(args, signal) {
  const result = JSON.parse(await output(args, signal));
  requireCheck(result.schema === 'sidework.search-checks.v1' && result.status === 'verified');
  return result;
}

function text(value) {
  return typeof value === 'string' && value.length > 0 && value.length <= 4096 && value === visibleText(value);
}

export async function listChecks(signal) {
  const {runs, unavailable_run_ids:missing} = await read(['list'], signal);
  requireCheck(Array.isArray(runs) && Array.isArray(missing) && missing.every(digest));
  const items = [...runs, ...missing.map(run_id => ({run_id, unavailable:true}))];
  requireCheck(new Set(items.map(item => item.run_id)).size === items.length);
  for (const item of items) {
    requireCheck(digest(item.run_id) && (item.unavailable || text(item.name)));
  }
  // If the last viewed set disappears, a same-name survivor must still be an explicit choice.
  const parent = inspect(opened);
  if (parent) {
    requireCheck(parent.isDirectory());
    const listed = new Set(items.map(item => item.run_id));
    for (const run_id of readdirSync(opened)) {
      if (digest(run_id) && !listed.has(run_id)) items.push({run_id, unavailable:true});
    }
  }
  return items;
}

function validate(run, id, candidateId, rule) {
  const {rows, total, candidates, candidate} = run;
  requireCheck(run.run_id === id && text(run.name) && Array.isArray(rows)
    && rows.length === total && total >= 1 && total <= 100 && new Set(rows.map(row => row.id)).size === total);
  const flexible = rows.some(row => row.alternatives?.length);
  requireCheck(flexible ? run.rule === rule : !run.rule && rule === 'target');
  const matches = (row, actual) => actual === row.expected
    || (rule === 'accepted' && row.alternatives?.includes(actual));
  const counts = {lost:0, gained:0, stayed_right:0, both_wrong:0};
  for (const row of rows) {
    requireCheck([row.id, row.query, row.expected, row.before, row.after].every(text));
    if ('alternatives' in row) {
      const values = row.alternatives;
      requireCheck(Array.isArray(values) && values.length <= 100 && values.every(text)
        && new Set(values).size === values.length && !values.includes(row.expected));
    }
    const before = matches(row, row.before), after = matches(row, row.after);
    const outcome = before ? (after ? 'stayed_right' : 'lost') : (after ? 'gained' : 'both_wrong');
    requireCheck(row.outcome === outcome);
    counts[outcome]++;
  }
  requireCheck(Object.entries(counts).every(([key, n]) => run.counts[key] === n)
    && run.before_matches === counts.lost + counts.stayed_right && run.after_matches === counts.gained + counts.stayed_right
    && run.selected_id === (rows.find(row => row.outcome === 'lost') ?? rows[0]).id);
  requireCheck(Array.isArray(candidates) && candidates.length <= 2
    && candidates.every((item, i) => item.version === i + 1 && digest(item.candidate_id))
    && new Set(candidates.map(item => item.candidate_id)).size === candidates.length
    && run.latest_candidate_id === (candidates.at(-1)?.candidate_id ?? null));
  if (!candidateId) return requireCheck(candidate === null);
  requireCheck(candidate.status === 'verified' && candidate.rule === run.rule
    && candidate.run_id === id && candidate.candidate_id === candidateId
    && candidates.some(item => item.candidate_id === candidateId && item.version === candidate.version)
    && digest(candidate.assignment_sha256) && candidate.total === total && candidate.rows.length === total);
  const results = new Map(candidate.rows.map(row => [row.id, row]));
  const totals = {fixed_loss:0, lost_win:0, new_regression:0, corrected_other:0, still_right:0, wrong:0, missing:0};
  for (const row of rows) {
    const item = results.get(row.id);
    requireCheck(item && item.query === row.query && item.expected === row.expected
      && (item.actual === null || text(item.actual)));
    const outcome = item.actual === null ? 'missing' : matches(row, item.actual)
      ? ({lost:'fixed_loss', both_wrong:'corrected_other'}[row.outcome] ?? 'still_right')
      : ({gained:'lost_win', stayed_right:'new_regression'}[row.outcome] ?? 'wrong');
    requireCheck(item.outcome === outcome);
    totals[outcome]++;
  }
  requireCheck(Object.entries(totals).every(([key, n]) => candidate.counts[key] === n)
    && candidate.matched === totals.fixed_loss + totals.corrected_other + totals.still_right
    && candidate.coverage === (totals.missing ? 'incomplete' : 'complete'));
}

function evidence({run_id, name, rows, candidates, candidate}) {
  const inputs = rows.map(({outcome, ...row}) => row);
  const answers = candidate?.rows.map(row => [row.id, row.actual]);
  return sha(JSON.stringify([run_id, name, inputs, candidates, candidate?.assignment_sha256, answers]));
}

// Remember only identifiers and digests. The importer's immutable store is never a UI write target.
function readView(folder) {
  const file = join(folder, 'review.json');
  for (const path of [views, folder]) {
    const info = inspect(path);
    if (!info) return null;
    requireCheck(info.isDirectory());
  }
  // A published directory without its decision is damage, never an invitation to reset it.
  requireCheck(inspect(file)?.isFile());
  const bytes = readSmall(file);
  const {checksum, ...fields} = JSON.parse(bytes);
  requireCheck(checksum === sha(JSON.stringify(fields)) && fields.schema === 'sidework.search-view.v1'
    && bytes.equals(Buffer.from(JSON.stringify({...fields, checksum}) + '\n')));
  return {fields, hash:sha(bytes)};
}

function commit(folder, previous, fields) {
  const checksum = sha(JSON.stringify(fields));
  const body = JSON.stringify({...fields, checksum}) + '\n';
  const hash = sha(body);
  if (previous?.hash !== hash) {
    mkdirSync(views, {mode:0o700, recursive:true});
    requireCheck(inspect(views).isDirectory());
    // First publish the complete directory so an interrupted first open cannot leave a blank pin.
    const dest = previous ? folder : mkdtempSync(join(views, '.opening-'));
    try {
      requireCheck(inspect(dest)?.isDirectory());
      const saved = spawnSync(python, ['-IB', join(root, 'desktop/search-review-save.py'), dest, previous?.hash ?? '-'],
        {input:body, env, timeout:1500, killSignal:'SIGKILL'});
      requireCheck(saved.status === 0);
      if (!previous) {
        requireCheck(readView(dest)?.hash === hash);
        renameSync(dest, folder);
      }
    } catch (error) {
      if (!previous) rmSync(dest, {recursive:true, force:true});
      throw error;
    }
  }
  requireCheck(readView(folder)?.hash === hash);
}

// A new version can arrive without changing the case the user is inspecting.
function revision({seen, ...choice}) {
  return {seen, selection:sha(JSON.stringify(choice))};
}

export class SelectionChanged extends Error {}

// Bind the complete response, including its final LF, to the two visible rows.
// On confirmation the publisher reruns the same reader under the decision lock.
export async function readPair(packet, expected, signal, confirmDigest) {
  const {run_id, candidate_id, rule, cases} = packet;
  const args = [run_id, '--candidate', candidate_id, '--rule', rule,
    '--case=' + cases[0].id, '--pin=' + cases[1].id];
  const allowed = Buffer.from(JSON.stringify(packet) + '\n');
  function decision() {
    const current = readView(join(views, run_id));
    if (!current || revision(current.fields).selection !== expected.selection) throw new SelectionChanged();
    return current.hash;
  }
  if (confirmDigest) requireCheck(sha(allowed) === confirmDigest);
  let bytes;
  try {
    bytes = confirmDigest
      ? await output([decision(), confirmDigest, ...args], signal, 'desktop/search-checks-publish.py')
      : await output(['pair', ...args], signal);
  } catch (error) {
    if (confirmDigest && error.code === 2) throw new SelectionChanged();
    if (confirmDigest && error.code === 3) return null;
    throw error;
  }
  requireCheck(bytes.equals(allowed));
  decision();
  return bytes;
}

export async function openCheck(id, signal, change = {}) {
  requireCheck(digest(id));
  const folder = join(views, id);
  const previous = readView(folder);
  const saved = previous?.fields;
  // A separate empty marker distinguishes first use from a displaced decision folder on restart.
  const marker = join(opened, id);
  const parent = inspect(opened);
  requireCheck(!parent || parent.isDirectory());
  const known = inspect(marker);
  if (known) requireCheck(known.isFile() && known.size === 0 && previous);
  if (change.expected) {
    requireCheck(saved && change.expected.seen.every((prior, i) => saved.seen[i] === prior));
    if (change.expected.selection !== revision(saved).selection) throw new SelectionChanged();
  }
  const chosen = 'candidate' in change ? change.candidate : saved?.candidate ?? null;
  requireCheck(chosen === null || digest(chosen));
  const rule = change.rule ?? saved?.rule ?? 'target';
  requireCheck(rule === 'target' || rule === 'accepted');
  const args = ['show', id, ...(chosen ? ['--candidate', chosen] : [])];
  // Always anchor the saved decision in the original target view, including on older five-field sets.
  const target = await read(args, signal);
  validate(target, id, chosen, 'target');
  let accepted;
  if (target.rule) {
    accepted = await read([...args, '--rule', 'accepted'], signal);
    validate(accepted, id, chosen, 'accepted');
    requireCheck(evidence(accepted) === evidence(target));
  }
  requireCheck(rule === 'target' || accepted);
  const run = rule === 'target' ? target : accepted;
  const other = accepted && (run === target ? accepted : target);
  const ids = run.candidates.map(item => item.candidate_id);
  // If a candidate and its marker both vanished, never substitute the new occupant of that slot.
  const snapshot = sha(JSON.stringify([id, run.name, target.rows]));
  if (saved) {
    requireCheck(saved.snapshot === snapshot && Array.isArray(saved.seen)
      && saved.seen.every((prior, index) => prior === ids[index]));
  }
  const focus = change.focus ?? (saved ? saved.focus : sha(run.selected_id));
  const pin = 'pin' in change ? change.pin : saved?.pin ?? null;
  const index = run.rows.findIndex(row => sha(row.id) === focus);
  const pinned = pin ? run.rows.findIndex((row, i) => sha(row.id) === pin
    && (row.outcome === 'gained' || other?.rows[i].outcome === 'gained')) : -1;
  requireCheck(index >= 0 && (pin === null || pinned >= 0));
  signal.throwIfAborted();
  const fields = {schema:'sidework.search-view.v1', snapshot, focus, pin, candidate:chosen, seen:ids};
  if (other) fields.rule = rule;
  commit(folder, previous, fields);
  if (!known) {
    mkdirSync(opened, {mode:0o700, recursive:true});
    requireCheck(inspect(opened).isDirectory());
    writeFileSync(marker, '', {mode:0o600, flag:'wx'});
  }
  return {run, other, index, pinned, revision:revision(fields)};
}
