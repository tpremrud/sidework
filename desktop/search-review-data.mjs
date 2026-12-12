import {execFile} from 'node:child_process';
import {createHash} from 'node:crypto';
import {closeSync, constants, existsSync, fstatSync, lstatSync, mkdirSync, openSync, readSync, renameSync,
  unlinkSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {promisify} from 'node:util';
import {dataRoot, root} from './job-client.mjs';

const scorer = join(root, 'runtime/search_review.py');
const packet = join(root, 'experiments/search/review/fixtures/historical-us-v1.json');
const summary = join(root, 'experiments/search/evidence/scale-1000/summary.json');
// The two pins are independent of the files being checked. Both describe the Dec 8 US run.
const packetHash = '678fd9a96dc98fbe9fc7b1af3bd262787eefc9837adab168b683f436139c4fa0';
const summaryHash = '9e84e5dc6a0de1e7d03c0d6b91c40982fcaccaed3ba4ab392301442794b5d183';
export const lossId = 'us:80253';
export const winId = 'us:91984';
export const installed = existsSync(scorer) || existsSync(packet);

const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const run = promisify(execFile);

function requireMatch(matches) {
  if (!matches) throw new Error('Saved search evidence could not be verified.');
}

function readSmall(path) {
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const file = fstatSync(fd);
    requireMatch(file.isFile() && file.size <= 65536);
    const bytes = Buffer.alloc(file.size + 1);
    requireMatch(readSync(fd, bytes) === file.size);
    return bytes.subarray(0, file.size);
  } finally {
    closeSync(fd);
  }
}

function evidence() {
  const bytes = readSmall(summary);
  requireMatch(sha(bytes) === summaryHash && sha(readSmall(packet)) === packetHash);
  return JSON.parse(bytes);
}

async function score(command, args, signal) {
  const {stdout} = await run(process.env.SIDEWORK_PYTHON || 'python3',
    ['-IB', scorer, command, packet, '--sha256', packetHash, ...args],
    {signal, timeout:5000, killSignal:'SIGKILL', maxBuffer:65536, env:{PATH:process.env.PATH, LANG:'en_US.UTF-8'}});
  const result = JSON.parse(stdout);
  const {output_sha256, ...body} = result;
  // The verifier emits canonical UTF-8 JSON with sorted keys and one trailing newline.
  requireMatch(output_sha256 === sha(JSON.stringify(body) + '\n'));
  return result;
}

async function verifySearch(rule, signal) {
  const original = evidence();
  const result = await score('verify', ['--rule', rule, '--case', lossId, '--pin', winId], signal);
  evidence();
  requireMatch(result.schema === 'sidework.search-review.result.v1' && result.status === 'verified'
    && result.kind === 'historical' && result.source === 'amazon-esci-us-task1' && result.scorer_version === '1'
    && result.run_id === original.run_id && result.input_sha256 === packetHash
    && result.source_rows_sha256 === original.rows_sha256 && result.queries === original.queries_scored
    && result.judged_pairs === original.candidates_scored && result.rule === rule
    && result.inspection?.id === lossId && result.pin?.id === winId);
  return {...result, mean:original.mean_ndcg_at_10};
}

const directory = join(dataRoot(), 'search-review');
const reviewFile = join(directory, 'review.json');

export class ReviewUnavailable extends Error {}

function privateFolder(create = false) {
  if (create) mkdirSync(directory, {mode:0o700, recursive:true});
  const folder = lstatSync(directory, {throwIfNoEntry:false});
  if (folder && !folder.isDirectory()) throw new ReviewUnavailable();
}

function readSelection() {
  try {
    privateFolder();
    if (!lstatSync(reviewFile, {throwIfNoEntry:false})) return null;
    const bytes = readSmall(reviewFile);
    const record = JSON.parse(bytes);
    const {checksum, ...fields} = record;
    requireMatch(bytes.equals(Buffer.from(JSON.stringify(record) + '\n'))
      && checksum === sha(JSON.stringify(fields)) && record.schema === 'sidework.search-selection.v1'
      && record.input_sha256 === packetHash && record.loss === lossId
      && [lossId, winId].includes(record.focus) && [null, winId].includes(record.pin)
      && ['priority', 'irrelevant'].includes(record.rule));
    return record;
  } catch {
    throw new ReviewUnavailable();
  }
}

export function checkReview(review) {
  evidence();
  if (!existsSync(scorer)) throw new Error('Search verifier unavailable.');
  if (readSelection()?.checksum !== review.selection.checksum) throw new ReviewUnavailable();
}

export async function openReview(signal) {
  const saved = readSelection();
  const result = await verifySearch(saved?.rule ?? 'priority', signal);
  const selection = saved ?? {
    schema:'sidework.search-selection.v1', run_id:result.run_id, input_sha256:result.input_sha256,
    scorer_version:result.scorer_version, loss:lossId, pin:null, focus:lossId, rule:result.rule,
    grades:{priority:result.output_sha256},
  };
  const original = result.rule === 'priority' ? result : await verifySearch('priority', signal);
  if (selection.run_id !== result.run_id || selection.scorer_version !== result.scorer_version
    || selection.grades?.priority !== original.output_sha256
    || selection.grades[result.rule] !== result.output_sha256) throw new ReviewUnavailable();
  const review = {selection, result};
  checkReview(review);
  return review;
}

// Commit just the local choice and linked grade digests. Original search evidence stays read-only.
export function saveChoice(review, choice, result = review.result) {
  const {checksum, ...before} = review.selection;
  const fields = {...before, ...choice, rule:result.rule, grades:{...before.grades, [result.rule]:result.output_sha256}};
  const selection = {...fields, checksum:sha(JSON.stringify(fields))};
  const pending = join(directory, 'review.next');
  try {
    privateFolder(true);
    const fd = openSync(pending, 'wx', 0o600);
    try {
      writeFileSync(fd, JSON.stringify(selection) + '\n');
      checkReview(review);
      renameSync(pending, reviewFile);
    } catch (error) {
      unlinkSync(pending);
      throw error;
    } finally {
      closeSync(fd);
    }
  } catch {
    throw new ReviewUnavailable();
  }
  return {selection, result};
}

export async function changeRule(review, signal) {
  const next = review.result.rule === 'priority' ? 'irrelevant' : 'priority';
  const result = await verifySearch(next, signal);
  signal.throwIfAborted();
  return saveChoice(review, {}, result);
}
