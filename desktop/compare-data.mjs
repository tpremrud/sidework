import {getProjectSession} from './session-link.mjs';
import {execFile} from 'node:child_process';
import {createHash, randomUUID} from 'node:crypto';
import {existsSync, realpathSync, lstatSync, mkdirSync, readFileSync, renameSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {dataRoot, root} from './job-client.mjs';

const cli = join(root, 'runtime/compare.py');
export const available = existsSync(cli);
export const token = () => randomUUID().replaceAll('-', '');
export const example = name => join(root, 'examples/compare', name, 'comparison.json');
export const remote = data => data.backend === 'archil';
export const backend = data => remote(data) ? 'Archil' : 'Local';

const inspector = join(root,'runtime/comparison_review.py');
const handoff = join(root,'runtime/comparison_repair.py');
export const repairCommand = (...args) => invoke(handoff,args);

export function compare(...args) {
  return invoke(['show','list'].includes(args[0])?inspector:cli,args);
}

function invoke(file,args) {
  // The controller owns its worker deadlines. A synchronous verifier can outlive the pane.
  return new Promise((resolve, reject) => {
    const child = execFile(process.env.SIDEWORK_PYTHON || 'python3', ['-IB', file, ...args],
      {maxBuffer:64 * 1024 * 1024, detached:true}, (error, stdout) => {
        let value;
        try { value = JSON.parse(stdout); } catch { /* Never display stderr or partial evidence. */ }
        if (!error && value && !value.error) return resolve(value);
        reject(new Error(value?.error || 'Check Python 3.11+ and the local comparison files.'));
      });
    child.stdin.end();
    child.stdin.on('error', () => {});
  });
}

function focusFile(key) {
  if (key!=='last' && !/^[a-f0-9]{32}$/.test(key)) throw Error('Invalid run ID.');
  return join(location(),key+'.json');
}

const location = () => join(dataRoot(), 'comparison-focus');
export function selection(key) {
  const file = focusFile(key);
  try {
    const stat = lstatSync(file);
    if (!stat.isFile() || stat.size > 16384) throw Error();
    const saved = JSON.parse(readFileSync(file, 'utf8'));
    if (!/^[a-f0-9]{32}$/.test(saved.run)) throw Error();
    return saved;
  } catch (error) {
    if (error.code === 'ENOENT') return {};
    throw Error('Check saved comparison selection.');
  }
}

export function remember(key, state) {
  const dir = location();
  mkdirSync(dir, {recursive:true, mode:0o700});
  if (!lstatSync(dir).isDirectory()) throw Error('Invalid comparison folder.');
  const tmp = join(dir, token());
  writeFileSync(tmp, JSON.stringify(state), {mode:0o600, flag:'wx'});
  renameSync(tmp, focusFile(key));
}

export async function report(choice) {
  const {run, rule, candidate, focus, pin} = choice;
  const result = await compare('show', run, ...rule ? ['--rule='+rule] : [],
    ...candidate ? ['--candidate='+candidate] : []);
  const {rows, jobs, selected} = result;
  const row = rows.find(r => r.id === focus) || rows[0];
  const protectedRow = rows.find(r => r.id === pin);
  if (rows.length && (rows.length !== result.count || (focus && row.id !== focus) || (pin && !protectedRow)))
    throw Error('Saved selection unavailable.');
  const job = jobs.find(j => j.id === selected);
  return {result, row, protectedRow, job};
}

export function pairArgs({run,candidate,rule,focus,pin}) {
  return ['pair',run,'--candidate='+candidate,'--rule='+rule,'--loss='+focus,'--pin='+pin];
}

function digestOf(path,limit) {
  const stat = lstatSync(path);
  if (!stat.isFile() || stat.size>limit || realpathSync(path)!==path) throw Error('Check the original files.');
  return createHash('sha256').update(readFileSync(path)).digest('hex');
}

export function savedFile(pair) {
  try {
    if (digestOf(pair.path,1<<20)===pair.digest) return true;
    throw Error('Repair file changed. Check the original bytes.');
  } catch (error) {
    if (error.code==='ENOENT') return false;
    throw error;
  }
}

export async function linked(pair) {
  const link = await getProjectSession(pair.project,pair.project);
  if (!link || link.cwd!==pair.project || digestOf(join(pair.project,pair.file),2<<20)!==pair.source_sha256)
    throw Error('Project or implementation changed. Check the repair source.');
  return link;
}
