import {execFile} from 'node:child_process';
import {createHash} from 'node:crypto';
import {lstatSync, readFileSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {mutnovsky} from './article.mjs';
import {dataRoot} from './job-client.mjs';

const worker = fileURLToPath(new URL('./article-summary.py', import.meta.url));
const digest = value => createHash('sha256').update(value).digest('hex');

function algorithmHash() {
  try {
    return digest(readFileSync(worker));
  } catch {
    return null;
  }
}

const algorithm = algorithmHash();

export function storedSummary(reading) {
  if (!algorithm || reading?.url !== mutnovsky.url || reading.bodyHash !== mutnovsky.bodyHash) return;
  const directory = join(dataRoot(), 'articles');
  const path = join(directory, reading.bodyHash + '.' + algorithm + '.summary.json');
  try {
    if (!lstatSync(directory).isDirectory()) return;
    const file = lstatSync(path);
    if (!file.isFile() || file.size > 8192) return;
    const data = JSON.parse(readFileSync(path, 'utf8'));
    if (data.source !== reading.url || data.algorithmHash !== algorithm || data.bodyHash !== reading.bodyHash
        || data.method !== 'opening-and-closing' || !['Local', 'Archil'].includes(data.origin)
        || !Array.isArray(data.extracts) || data.extracts.length !== 2) return;
    const [first, last] = data.extracts;
    if (!data.extracts.every(text => typeof text === 'string' && text.length)
        || first.length + last.length > 400 || !reading.body[0].startsWith(first)
        || !reading.body.at(-1).endsWith(last) || data.extractHash !== digest(first + '\n' + last)) return;
    return {summary: first + ' … ' + last, origin: data.origin};
  } catch {
    return;
  }
}

export async function summarize(reading) {
  if (!algorithm || reading?.url !== mutnovsky.url || !reading.body?.length
      || digest(reading.body.join('\n\n')) !== mutnovsky.bodyHash) throw new Error('No verified article.');
  const cached = storedSummary(reading);
  if (cached) return cached;
  const args = ['-I', '-S', '-B', worker, join(dataRoot(), 'articles'), reading.url, mutnovsky.bodyHash];
  await new Promise((resolve, reject) => {
    execFile(process.env.SIDEWORK_PYTHON || 'python3', args, {
      env: {PATH: process.env.PATH}, timeout: 5000, maxBuffer: 4096,
    }, error => error ? reject(new Error('Summary unavailable.')) : resolve());
  });
  const result = storedSummary(reading);
  if (!result) throw new Error('Summary unavailable.');
  return result;
}
