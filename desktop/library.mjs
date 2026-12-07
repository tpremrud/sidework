import {createHash, randomUUID} from 'node:crypto';
import {linkSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync} from 'node:fs';
import {homedir} from 'node:os';
import {join} from 'node:path';
import {article} from './article.mjs';

export const maxLinkLength = 8192;
const bundledId = 'sidework:field-notes/star-trails';

function savedDirectory() {
  const data = process.env.SIDEWORK_DATA_DIR || join(process.env.XDG_DATA_HOME || join(homedir(), '.local', 'share'), 'sidework');
  return join(data, 'saved');
}

function canonicalLink(input) {
  const value = input.trim();
  if (value === article.url) return value;
  if (!/^https?:\/\//i.test(value) || /[\s\p{Cc}\p{Cf}\\]/u.test(value)) {
    throw new Error('Paste one complete http or https link.');
  }
  let url;
  try { url = new URL(value); } catch { throw new Error('Check the address and try again.'); }
  if (url.username || url.password) throw new Error('Remove credentials from the link before saving.');
  return url.href;
}

export function normalizeLink(input) {
  if (input.trim().length > maxLinkLength) throw new Error(`Links can contain up to ${maxLinkLength} characters.`);
  const url = canonicalLink(input);
  if (url.length > maxLinkLength) throw new Error(`Encoded link exceeds ${maxLinkLength} characters.`);
  return url;
}

function recordName(id) {
  return createHash('sha256').update(id).digest('hex') + '.json';
}

function readRecord(directory, name) {
  const record = JSON.parse(readFileSync(join(directory, name), 'utf8'));
  const url = record.url === bundledId ? article.url : canonicalLink(record.url);
  if (recordName(record.url) !== name || typeof record.savedAt !== 'string' || !Number.isFinite(Date.parse(record.savedAt))) {
    throw new Error('Unreadable saved link.');
  }
  return {url, savedAt: record.savedAt};
}

export function readLibrary() {
  const directory = savedDirectory();
  let names;
  try { names = readdirSync(directory); } catch (error) {
    if (error.code === 'ENOENT') return {links: [], skipped: 0};
    throw error;
  }
  const links = [];
  let skipped = 0;
  for (const name of names) {
    if (!/^[a-f\d]{64}\.json$/.test(name)) continue;
    try { links.push(readRecord(directory, name)); } catch { skipped++; }
  }
  links.sort((a, b) => b.savedAt.localeCompare(a.savedAt) || a.url.localeCompare(b.url));
  return {links, skipped};
}

export function saveLink(input) {
  const url = normalizeLink(input);
  const id = url === article.url ? bundledId : url;
  const directory = savedDirectory();
  mkdirSync(directory, {recursive: true, mode: 0o700});
  const temp = join(directory, `.${randomUUID()}.tmp`);
  const name = recordName(id);
  const savedAt = new Date().toISOString();
  try {
    writeFileSync(temp, JSON.stringify({url: id, savedAt}) + '\n', {flag: 'wx', mode: 0o600, flush: true});
    // Publish only a complete record. A competing save of the same link keeps its original date.
    try { linkSync(temp, join(directory, name)); } catch (error) {
      if (error.code !== 'EEXIST') throw error;
      return {...readRecord(directory, name), added: false};
    }
    return {url, savedAt, added: true};
  } finally {
    rmSync(temp, {force: true});
  }
}
