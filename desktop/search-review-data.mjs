import {execFile} from 'node:child_process';
import {createHash} from 'node:crypto';
import {closeSync, constants, existsSync, fstatSync, openSync, readSync} from 'node:fs';
import {join} from 'node:path';
import {promisify} from 'node:util';
import {root} from './job-client.mjs';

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

export async function verifySearch(rule, signal) {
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
