import assert from 'node:assert/strict';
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
