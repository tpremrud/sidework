import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {cp, mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {boardHash, checkRestore, verifyRecovery} from './verify-recovery.mjs';

const folder = n => fileURLToPath(new URL('./recovery/trial-' + n, import.meta.url));
const read = (dir, file) => readFile(join(dir, file));

test('replay three distinct recorded replacements without credentials', async () => {
  const sandboxes = new Set();
  const locations = new Set();
  const browsers = new Set();
  for (const number of [1, 2, 3]) {
    const dir = folder(number);
    const trace = JSON.parse(await read(dir, 'trace.json'));
    assert.equal(trace.trial, number);
    assert.match(await verifyRecovery(dir), /Recorded · Archil/);
    for (const frame of [trace.before, trace.after]) {
      sandboxes.add(frame.sandbox);
      browsers.add(frame.browser);
      locations.add(frame.location);
    }
  }
  assert.equal(sandboxes.size, 6);
  assert.equal(browsers.size, 6);
  assert.equal(locations.size, 3);
});

test('unchanged score cannot excuse a moved food cell, an early write or a reused browser', async () => {
  const dir = folder(1);
  const [raw, saved, restored] = await Promise.all(['trace.json', 'saved.json', 'restored.json'].map(f => read(dir, f)));
  const trace = JSON.parse(raw);
  const changed = boardHash({...trace.before.game, food: 1});
  assert.notEqual(changed, trace.before.canvas);
  for (const change of [
    {canvas: changed, stillCanvas: changed}, {posts: 1}, {stillMs: 100}, {control: 'Pause'},
    {browser: trace.before.browser}, {emptyContext: false}, {sandbox: trace.before.sandbox},
    {location: 'f'.repeat(64)}, {game: {...trace.before.game, revision: 4}},
  ]) {
    const after = {...trace.after, ...change};
    assert.equal(after.score, trace.before.score);
    assert.throws(() => checkRestore({...trace, after}, saved, restored));
  }
  const rejected = await read(dir, 'rejected-copy.json');
  assert.throws(() => checkRestore(trace, saved, rejected), /Save bytes changed/);
  assert.deepEqual(checkRestore(trace, saved, restored), trace.before.game);
});

test('withdraw the claim if an independent observation is absent or disagrees', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'snake-record-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  await cp(folder(2), dir, {recursive: true});
  const mutate = async (file, change) => {
    const original = await read(dir, file);
    await writeFile(join(dir, file), change(original.toString()));
    await assert.rejects(verifyRecovery(dir), undefined, file);
    await writeFile(join(dir, file), original);
  };
  await mutate('operations.ndjson', raw => raw.replace('confirmed-stop', 'stop-requested'));
  await mutate('operations.ndjson', raw => raw.replace('before input', 'after input'));
  await mutate('history.json', raw => raw.replace('Save checked before launch', 'Check skipped'));
  await mutate('rejected-copy.json', raw => raw.replace('"score":1', '"score":0'));
  await mutate('trace.json', raw => JSON.stringify({...JSON.parse(raw), elapsedMs: 1}));
  await mutate('trace.json', raw => {
    const trace = JSON.parse(raw);
    trace.times.retired = trace.times.opened;
    return JSON.stringify(trace);
  });
  await mutate('next.json', raw => raw.replace('"moves":3', '"moves":2'));
  assert.match(await verifyRecovery(dir), /Recorded · Archil/);
});

test('an altered provider interval, source revision or browser version invalidates the recording', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'snake-observations-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  await cp(folder(3), dir, {recursive: true});
  for (const [file, original, edited] of [
    ['operations.ndjson', '08:33:26.886Z', '08:33:36.886Z'],
    ['operations.ndjson', '08:33:29.058Z', '08:33:39.058Z'],
    ['trace.json', '41d7414', '91d7414'],
    ['operations.ndjson', '159.0.8154.59', '159.0.8154.58'],
  ]) {
    const text = (await read(dir, file)).toString();
    assert.ok(text.includes(original));
    await writeFile(join(dir, file), text.replace(original, edited));
    await assert.rejects(verifyRecovery(dir), undefined, original);
    await writeFile(join(dir, file), text);
  }
  assert.match(await verifyRecovery(dir), /4346 ms/);
});

test('a damaged batch or a swapped trial never prints a successful replay', async t => {
  const root = await mkdtemp(join(tmpdir(), 'snake-batch-'));
  t.after(() => rm(root, {recursive: true, force: true}));
  const dir = join(root, 'trial-2');
  await cp(folder(2), dir, {recursive: true});
  const cli = fileURLToPath(new URL('./verify-recovery.mjs', import.meta.url));
  const replay = (last = dir) => spawnSync(process.execPath, [cli, folder(1), last], {encoding: 'utf8'});
  const checkFailure = last => {
    const result = replay(last);
    assert.equal(result.status, 1);
    assert.equal(result.stdout, '');
    assert.match(result.stderr, /Recovery not verified/);
  };
  await writeFile(join(dir, 'restored.json'), await read(dir, 'rejected-copy.json'));
  checkFailure();
  await cp(folder(1), dir, {recursive: true});
  checkFailure();
  checkFailure(dir + '/.');
  await assert.rejects(verifyRecovery(dir + '/.'));
  const copy = join(root, 'another-copy');
  await cp(folder(1), copy, {recursive: true});
  assert.match(await verifyRecovery(copy), /9634 ms/);
  checkFailure(copy);
  await cp(folder(2), dir, {recursive: true});
  const intact = replay(dir + '/.');
  assert.equal(intact.status, 0);
  assert.equal(intact.stdout.trim().split('\n').length, 2);
});
