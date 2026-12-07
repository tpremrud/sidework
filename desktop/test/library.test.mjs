import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdtempSync, readdirSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';
import {promisify} from 'node:util';
import {article} from '../article.mjs';
import {normalizeLink, readLibrary, saveLink} from '../library.mjs';

const run = promisify(execFile);

test('a saved URL survives reopen, and simultaneous saves preserve distinct entries', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'sidework-test-'));
  const previous = process.env.SIDEWORK_DATA_DIR;
  process.env.SIDEWORK_DATA_DIR = dir;
  t.after(() => {
    if (previous === undefined) delete process.env.SIDEWORK_DATA_DIR;
    else process.env.SIDEWORK_DATA_DIR = previous;
    rmSync(dir, {recursive: true, force: true});
  });

  const moduleUrl = JSON.stringify(new URL('../library.mjs', import.meta.url).href);
  const relaunch = script => run(process.execPath, ['--input-type=module', '-e', script]);
  const url = 'https://example.org/field-notes#first';
  assert.deepEqual(readLibrary(), {links: [], skipped: 0});
  const original = saveLink(' HTTPS://Example.org:443/field-notes#first ');
  const duplicate = saveLink(url);
  assert.equal(original.url, url);
  assert.deepEqual(duplicate, {...original, added: false});
  saveLink(article.url);

  const urls = Array.from({length: 8}, (_, i) => 'https://example.org/parallel/' + (i % 4));
  await Promise.all(urls.map(value => relaunch(`import {saveLink} from ${moduleUrl}; saveLink(${JSON.stringify(value)})`)));
  const {stdout} = await relaunch(`import {readLibrary} from ${moduleUrl}; console.log(JSON.stringify(readLibrary()))`);
  const reopened = JSON.parse(stdout);
  assert.equal(reopened.skipped, 0);
  assert.deepEqual(reopened.links.map(link => link.url).sort(), [...new Set([original.url, article.url, ...urls])].sort());

  const directory = join(dir, 'saved');
  assert.equal(readdirSync(directory).length, 6);
  writeFileSync(join(directory, '0'.repeat(64) + '.json'), 'truncated');
  assert.equal(readLibrary().skipped, 1);
  assert.equal(readLibrary().links.length, 6);

  // An earlier build could publish a record whose percent-encoded URL exceeded its input limit.
  const legacy = {url: new URL('https://example.org/' + 'ก'.repeat(1000)).href, savedAt: original.savedAt};
  const name = createHash('sha256').update(legacy.url).digest('hex') + '.json';
  writeFileSync(join(directory, name), JSON.stringify(legacy));
  assert.ok(readLibrary().links.some(link => link.url === legacy.url));
});

test('admit only web links or the exact bundled article URL', () => {
  for (const bad of ['', 'file:///etc/hosts', 'javascript:alert(1)', 'https://u:p@example.org',
    'https://example.org/\u001b[2J', 'https://one.example/\nhttps://two.example/']) {
    assert.throws(() => normalizeLink(bad));
  }
  assert.equal(normalizeLink(article.url), article.url);
  assert.equal(normalizeLink('https://example.org/a?q=help#here'), 'https://example.org/a?q=help#here');
});

test('the length limit applies after Unicode URL encoding, including the exact boundary', () => {
  const prefix = 'https://example.org/';
  const encoded = 'ก'.repeat(900);
  const padding = 'a'.repeat(8192 - new URL(prefix + encoded).href.length);
  const atLimit = prefix + encoded + padding;
  const normalized = normalizeLink(atLimit);
  assert.equal(normalized.length, 8192);
  assert.equal(normalizeLink(normalized), normalized);
  assert.throws(() => normalizeLink(atLimit + 'ก'), /Encoded link exceeds 8192 characters/);
});
