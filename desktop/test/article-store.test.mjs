import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {fetchContents, storedContents} from '../article-store.mjs';
import {earthrise, mutnovsky, readingFor} from '../article.mjs';
import {reviewedPng} from '../graphics.mjs';

const url = 'https://science.nasa.gov/earth/earth-observatory/mutnovsky-volcano-154598/';

function library(t) {
  const root = mkdtempSync(join(tmpdir(), 'article-store-'));
  const before = process.env.SIDEWORK_DATA_DIR;
  process.env.SIDEWORK_DATA_DIR = root;
  t.after(() => {
    if (before === undefined) delete process.env.SIDEWORK_DATA_DIR;
    else process.env.SIDEWORK_DATA_DIR = before;
    rmSync(root, {recursive: true, force: true});
  });
  return root;
}

test('the separately credited lead is the reviewed JSC image', () => {
  assert.equal(mutnovsky.url, url);
  assert.match(mutnovsky.credit, /NASA Johnson Space Center/);
  assert.match(mutnovsky.credit, /ISS069-E-71135/);
  const image = readFileSync(mutnovsky.imagePath);
  assert.deepEqual([image.readUInt32BE(16), image.readUInt32BE(20)], [720, 480]);
  assert.equal(createHash('sha256').update(image).digest('hex'),
    '0077cc1d7c752b3e8d2509ab08ba38cab6e365b152d3e6eb9734251fcdaca1b5');
});

test('a substituted, damaged or missing photo cannot appear under a different credit', t => {
  const imagePath = join(library(t), 'still.png');
  const copy = {...mutnovsky, imagePath};
  assert.equal(reviewedPng(copy), null);
  assert.equal(reviewedPng({...mutnovsky, imagePath: earthrise.imagePath}), null);
  const bytes = readFileSync(mutnovsky.imagePath);
  writeFileSync(imagePath, bytes.subarray(0, 24));
  assert.equal(reviewedPng(copy), null);
  writeFileSync(imagePath, bytes);
  assert.deepEqual(reviewedPng(copy), bytes);
});

test('a link cannot opt another source, edition or credential into retrieval', async t => {
  const root = library(t);
  let calls = 0;
  assert.equal(readingFor(url), undefined);
  for (const link of [url + '?edition=2', url + '?utm_campaign=anything',
    url.replace('science.', 'reader@science.'), 'https://example.org/', 'file:///private']) {
    await assert.rejects(fetchContents(link, () => calls++), /Link only/);
    assert.equal(storedContents(link), undefined);
  }
  assert.equal(calls, 0);
  assert.deepEqual(readdirSync(root), []);
});

test('only a status or Retry-After header can block another user request', async t => {
  const root = library(t);
  for (const response of [
    new Response('', {status: 429}),
    new Response('', {status: 503, headers: {'Retry-After': '120'}}),
    new Response('', {headers: {'Retry-After': '60'}}),
  ]) {
    await assert.rejects(fetchContents(url, async () => response), {name: 'ExaRateLimit'});
  }
  await assert.rejects(fetchContents(url, async () => {
    throw new Error('Exa limit · Link only.');
  }), {message: 'Link only · Text unavailable.'});
  assert.deepEqual(readdirSync(root), []);
});

test('a partial, oversized, rate-limited or failed reply never becomes an article', async t => {
  const root = library(t);
  const incomplete = '# Mutnovsky Volcano - NASA Science\nURL: ' + url +
    '\nAuthor: NASA Earth Observatory\n\na\n\nb\n\nc\n\nd\n\ne\n\n### References & Resources';
  const result = {content: [{type: 'text', text: incomplete}]};
  const data = JSON.stringify({jsonrpc: '2.0', id: 3, result});
  for (const reply of [
    new Response(data), new Response('event: message\ndata: ' + data + '\n\n'),
    new Response('x'.repeat(262145)), new Response('PRIVATE-FAILURE', {status: 429}),
    new Response('private exception', {status: 500}), new Response('{}'),
    Response.json({jsonrpc: '2.0', id: 3, result: {...result, isError: true}}),
  ]) {
    const calls = [];
    const request = async (endpoint, options) => {
      calls.push({endpoint, options});
      return reply;
    };
    await assert.rejects(fetchContents(url, request), /Link only|Exa limit/);
    assert.equal(calls.length, 1);
    const [{endpoint, options}] = calls;
    assert.equal(endpoint, 'https://mcp.exa.ai/mcp');
    assert.equal(options.redirect, 'error');
    assert.equal(options.credentials, 'omit');
    assert.deepEqual(JSON.parse(options.body).params,
      {name: 'web_fetch_exa', arguments: {urls: [url], maxCharacters: 20000}});
    assert.equal(storedContents(url), undefined);
  }
  assert.deepEqual(readdirSync(root), []);
});
