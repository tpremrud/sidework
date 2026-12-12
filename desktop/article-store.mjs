import {createHash, randomUUID} from 'node:crypto';
import {lstatSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {mutnovsky} from './article.mjs';
import {storedSummary} from './article-summary.mjs';
import {dataRoot} from './job-client.mjs';

const unavailable = 'Link only · Text unavailable.';
export class ExaRateLimit extends Error {
  constructor() {
    super('Exa limit · Link only.');
    this.name = 'ExaRateLimit';
  }
}
const endpoint = 'https://mcp.exa.ai/mcp';

function matches(body) {
  return Array.isArray(body) && body.length === 5 && body.every(p => typeof p === 'string')
    && createHash('sha256').update(body.join('\n\n')).digest('hex') === mutnovsky.bodyHash;
}

function directory() {
  return join(dataRoot(), 'articles');
}

function path() {
  return join(directory(), mutnovsky.bodyHash + '.json');
}

export function storedContents(url) {
  if (url !== mutnovsky.url) return;
  try {
    if (!lstatSync(directory()).isDirectory()) return;
    const file = lstatSync(path());
    if (!file.isFile() || file.size > 32_768) return;
    const record = JSON.parse(readFileSync(path(), 'utf8'));
    if (record.url === url && matches(record.body)) {
      const reading = {...mutnovsky, body: record.body};
      return {...reading, ...storedSummary(reading)};
    }
  } catch {
    // An unreadable snapshot is still a usable link.
  }
}

function save(body) {
  mkdirSync(directory(), {recursive: true, mode: 0o700});
  if (!lstatSync(directory()).isDirectory()) throw new Error('Invalid article directory');
  const temp = join(directory(), '.' + randomUUID());
  try {
    const record = {url: mutnovsky.url, savedAt: new Date().toISOString(), body};
    writeFileSync(temp, JSON.stringify(record), {flag: 'wx', mode: 0o600, flush: true});
    renameSync(temp, path());
  } finally {
    rmSync(temp, {force: true});
  }
}

async function readReply(response) {
  const chunks = [];
  let bytes = 0;
  for await (const chunk of response.body) {
    bytes += chunk.length;
    if (bytes > 256 * 1024) throw new Error(unavailable);
    chunks.push(chunk);
  }
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  const data = raw.split(/\r?\n/).filter(line => line.startsWith('data:'));
  const reply = JSON.parse(data.length === 1 ? data[0].slice(5) : raw);
  if (reply.jsonrpc !== '2.0' || reply.id !== 3 || reply.error || reply.result?.isError) {
    throw new Error(unavailable);
  }
  const items = reply.result.content;
  if (items.length !== 1 || items[0].type !== 'text') throw new Error(unavailable);
  const parts = items[0].text.split(/\r?\n\s*\r?\n/).map(part => part.trim().replace(/\s+/g, ' '));
  if (parts[0] !== '# Mutnovsky Volcano - NASA Science URL: ' + mutnovsky.url + ' Author: ' + mutnovsky.publisher) {
    throw new Error(unavailable);
  }
  const end = parts.indexOf('### References & Resources');
  const body = parts.slice(end - 5, end);
  if (end < 5 || !matches(body)) throw new Error(unavailable);
  return body;
}

export async function fetchContents(url, request = fetch) {
  if (url !== mutnovsky.url) throw new Error(unavailable);
  const cached = storedContents(url);
  if (cached) return cached;
  let body;
  try {
    const response = await request(endpoint, {
      method: 'POST', redirect: 'error', credentials: 'omit', signal: AbortSignal.timeout(20_000),
      headers: {'Content-Type': 'application/json', Accept: 'application/json, text/event-stream',
        'User-Agent': 'SideWork-Explore/1.0'},
      body: JSON.stringify({jsonrpc: '2.0', id: 3, method: 'tools/call', params: {
        name: 'web_fetch_exa', arguments: {urls: [mutnovsky.url], maxCharacters: 20_000},
      }}),
    });
    if (response.status === 429 || response.headers.has('retry-after')) throw new ExaRateLimit();
    if (!response.ok) throw new Error(unavailable);
    body = await readReply(response);
  } catch (error) {
    if (error instanceof ExaRateLimit) throw error;
    throw new Error(unavailable);
  }
  try {
    save(body);
  } catch {
    throw new Error('Link only · Save failed.');
  }
  return {...mutnovsky, body};
}
