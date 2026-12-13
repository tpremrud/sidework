import {execFile} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {existsSync, lstatSync, mkdirSync, readFileSync, renameSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {dataRoot, root} from './job-client.mjs';

const cli = join(root, 'runtime/compare.py');
export const available = existsSync(cli);
export const token = () => randomUUID().replaceAll('-', '');
export const example = name => join(root, 'examples/compare', name, 'comparison.json');
export const remote = data => data.backend === 'archil';
export const backend = data => remote(data) ? 'Archil' : 'Local';

export function compare(...args) {
  // The controller owns its worker deadlines. A synchronous verifier can outlive the pane.
  return new Promise((resolve, reject) => {
    const child = execFile(process.env.SIDEWORK_PYTHON || 'python3', ['-IB', cli, ...args],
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

const location = () => join(dataRoot(), 'comparison-focus');
export function selection(key) {
  const file = join(location(), key + '.json');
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
  renameSync(tmp, join(dir, key + '.json'));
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
