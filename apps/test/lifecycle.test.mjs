import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import {createHash} from 'node:crypto';
import {fork, spawnSync} from 'node:child_process';
import {cp, mkdtemp, mkdir, readFile, readdir, realpath, rm, rmdir, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {registerApp} from '../registry.mjs';

async function counter(t, sharedLibrary) {
  const tmp = await realpath(await mkdtemp(join(tmpdir(), 'sidework-preview-')));
  const launched = new Set();
  t.after(async () => {
    for (const child of launched) child.kill('SIGKILL');
    await rm(tmp, {recursive: true, force: true});
  });
  const root = join(tmp, 'Counter');
  const sdk = join(tmp, 'modules');
  const dist = join(sdk, 'disk/dist');
  await mkdir(root);
  await mkdir(dist, {recursive: true});
  const fixture = new URL('./fixtures/archil-sdk.mjs', import.meta.url).href;
  for (const module of ['index', 'tunnel']) {
    await writeFile(join(dist, module + '.mjs'), 'export * from ' + JSON.stringify(fixture));
  }
  await writeFile(join(root, 'server.mjs'), 'a prepared app');
  await writeFile(join(root, 'sidework-app.json'), JSON.stringify({
    name: 'Counter', image: 'node:24-bookworm', command: 'node server.mjs', port: 3000,
    files: ['server.mjs'], saveFile: 'save.txt',
  }));
  const oldLibrary = process.env.SIDEWORK_DATA_DIR;
  process.env.SIDEWORK_DATA_DIR = sharedLibrary || join(tmp, 'library');
  if (!sharedLibrary) t.after(() => {
    if (oldLibrary === undefined) delete process.env.SIDEWORK_DATA_DIR;
    else process.env.SIDEWORK_DATA_DIR = oldLibrary;
  });
  const app = await registerApp(root);
  const env = {...process.env, TEST_CLOUD: tmp, ARCHIL_REGION: 'test', ARCHIL_DISK_ID: 'local',
    ARCHIL_API_KEY: 'fixture', SIDEWORK_ARCHIL_MODULES: sdk};
  const state = async () => JSON.parse(await readFile(join(app.dir, 'state.json')));
  const entrypoint = fileURLToPath(new URL('../archil.mjs', import.meta.url));
  const cli = (...expected) => spawnSync(process.execPath, [entrypoint, 'open', root, ...expected],
    {env, encoding: 'utf8', timeout: 3000});
  function invoke(action, library = env.SIDEWORK_DATA_DIR, ...expected) {
    const child = fork(entrypoint, [action, root, ...expected], {env: {...env, SIDEWORK_DATA_DIR: library}, silent: true, execArgv: []});
    launched.add(child);
    const ended = new Promise(resolve => child.once('exit', code => {launched.delete(child); resolve(code);}));
    const ready = new Promise(resolve => child.once('message', resolve));
    return {ended, ready, child};
  }
  async function address(call) {
    const message = await Promise.race([call.ready, call.ended.then(() => null)]);
    assert.equal(message?.type, 'preview-ready', JSON.stringify(await state()));
    return message.url;
  }

  const toggle = (name, on = true) => on ? writeFile(join(tmp, name), 'yes') : rm(join(tmp, name));
  const operations = async () => (await readFile(join(tmp, 'operations'), 'utf8')).trim().split('\n');
  async function rejectOpen() {
    const call = invoke('open');
    assert.equal((await call.ready).type, 'preview-error');
    assert.equal(await call.ended, 1);
    assert.equal((await state()).status, 'error');
  }
  return {version: app.version, cli, root, tmp, library: env.SIDEWORK_DATA_DIR, dir: app.dir, invoke, address, state, toggle, operations, rejectOpen};
}

async function changeRegistration(root) {
  const file = join(root, 'sidework-app.json');
  const config = JSON.parse(await readFile(file));
  await writeFile(file, JSON.stringify({...config, name: 'Another version'}));
  return registerApp(root);
}

async function refused(call, reason) {
  const reply = await Promise.race([call.ready, call.ended.then(() => null)]);
  assert.equal(reply?.type, 'preview-error');
  assert.match(reply.message, reason);
  assert.equal(await call.ended, 1);
}

test('Open with a stale selection stops before state, SDK and sandbox work', {timeout: 15_000}, async t => {
  const {root, version, dir, invoke, address, operations, state, toggle} = await counter(t);
  const newer = await changeRegistration(root);
  assert.notEqual(newer.version, version);
  const files = await readdir(dir);
  await toggle('watch-sdk');
  for (const stale of [version, '', 'wrong']) {
    await refused(invoke('open', undefined, stale), /App changed/);
    assert.deepEqual(await readdir(dir), files);
    await assert.rejects(operations(), {code: 'ENOENT'});
  }
  const fresh = invoke('open', undefined, newer.version);
  await address(fresh);
  assert.equal((await state()).events[0].detail, newer.name);
  assert.deepEqual(await operations(), ['sdk', 'mkdir', 'create', 'run']);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal(await fresh.ended, 0);
});

test('a source-only update refuses the old version and leaves stopped evidence intact', {timeout: 15_000}, async t => {
  const {root, version, invoke, address, state, operations, toggle} = await counter(t);
  const first = invoke('open', undefined, version);
  await fetch(await address(first), {method: 'POST'});
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  const stopped = await state();
  const before = await operations();
  await writeFile(join(root, 'server.mjs'), 'same manifest, different file');
  const current = await registerApp(root);
  assert.notEqual(current.version, version);
  await toggle('watch-sdk');
  await refused(invoke('open', undefined, version), /App changed/);
  assert.deepEqual(await operations(), before);
  assert.deepEqual(await state(), stopped);
});

test('a new registration cannot reuse the previous version’s tunnel', {timeout: 15_000}, async t => {
  const {root, version, invoke, address, state, operations} = await counter(t);
  const first = invoke('open');
  const url = await address(first);
  const matching = invoke('open', undefined, version);
  assert.equal(await address(matching), url);
  assert.equal(await matching.ended, 0);
  const newer = await changeRegistration(root);
  const running = await state();
  await refused(invoke('open', undefined, newer.version), /Stop the previous preview/);
  await refused(invoke('open', undefined, version), /App changed/);
  assert.deepEqual(await state(), running);
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run']);
  assert.equal(await (await fetch(url)).text(), '0');
  assert.equal(await invoke('stop', undefined, version).ended, 0);
  assert.equal(await first.ended, 0);
  const next = invoke('open', undefined, newer.version);
  await address(next);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal(await next.ended, 0);
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop', 'start', 'run', 'stop']);
});

test('a direct CLI caller can detect a conflict without the Projects reply channel', {timeout: 15_000}, async t => {
  const {root, version, cli, invoke, address, operations} = await counter(t);
  const first = invoke('open');
  await address(first);
  assert.equal(cli(version).status, 0);
  const newer = await changeRegistration(root);
  assert.equal(cli().status, 0);
  assert.equal(cli(version).status, 1);
  const conflict = cli(newer.version);
  assert.equal(conflict.status, 1);
  assert.match(conflict.stderr, /Stop the previous preview/);
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run']);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal(await first.ended, 0);
});

test('a guarded Open cannot assume the version of an older unmarked preview', {timeout: 15_000}, async t => {
  const {version, dir, invoke, address, state, operations} = await counter(t);
  const first = invoke('open', undefined, version);
  const url = await address(first);
  const previous = await state();
  delete previous.writer.version;
  await writeFile(join(dir, 'state.json'), JSON.stringify(previous));
  await refused(invoke('open', undefined, version), /Stop the previous preview/);
  const legacy = invoke('open');
  assert.equal(await address(legacy), url);
  assert.equal(await legacy.ended, 0);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal(await first.ended, 0);
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop']);
});

test('reuse a running preview, stop it, and resume the saved app in another process', {timeout: 30_000}, async t => {
  const {invoke, address, state} = await counter(t);
  const first = invoke('open');
  const url = await address(first);
  const duplicate = invoke('open');
  assert.equal(await address(duplicate), url);
  assert.equal(await duplicate.ended, 0);
  assert.equal(await (await fetch(url, {method: 'POST'})).text(), '1');
  assert.equal(await invoke('stop').ended, 0);
  assert.equal(await first.ended, 0);
  const stopped = await state();
  assert.equal(stopped.status, 'stopped');

  const second = invoke('open');
  const resumed = await address(second);
  assert.equal(await (await fetch(resumed)).text(), '1');
  assert.equal((await state()).saveDigest, stopped.saveDigest);
  assert.equal(await (await fetch(resumed, {method: 'POST'})).text(), '2');
  assert.equal(await invoke('stop').ended, 0);
  assert.equal(await second.ended, 0);
  const final = await state();
  assert.equal(final.status, 'stopped');
  assert.notEqual(final.saveDigest, stopped.saveDigest);
  const phases = final.events.map(event => event.phase);
  assert.equal(phases.filter(phase => phase === 'Sandbox launched').length, 1);
  assert.equal(phases.filter(phase => phase === 'Sandbox restarted').length, 1);
  assert.equal(phases.filter(phase => phase === 'Sandbox stopped').length, 2);
  assert.ok(phases.includes('Saved file restored'));
});

test('changing one byte cannot reset the trusted save, even on a second open', {timeout: 30_000}, async t => {
  const {invoke, address, state, tmp, rejectOpen} = await counter(t);
  const first = invoke('open');
  const url = await address(first);
  assert.equal(await (await fetch(url, {method: 'POST'})).text(), '1');
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  const {saveDigest} = await state();
  const save = join(tmp, 'save.txt');
  await writeFile(save, '0');
  for (let attempt = 0; attempt < 2; attempt++) {
    await rejectOpen();
    const failure = await state();
    assert.equal(failure.saveDigest, saveDigest);
    assert.equal(failure.status, 'error');
    assert.ok(!failure.events.some(event => event.phase === 'Saved file restored'));
    assert.equal(await readFile(save, 'utf8'), '0');
  }
  await writeFile(save, '1');
  const retry = invoke('open');
  assert.equal(await (await fetch(await address(retry))).text(), '1');
  await invoke('stop').ended;
  assert.equal(await retry.ended, 0);
  assert.ok((await state()).events.some(event => event.phase === 'Saved file restored'));
});

test('an unconfirmed stop blocks another image from opening the same save', {timeout: 15_000}, async t => {
  const {root, invoke, address, state, toggle, operations, rejectOpen} = await counter(t);
  await toggle('block-stop');
  const first = invoke('open');
  await address(first);
  await invoke('stop').ended;
  assert.equal(await first.ended, 1);
  assert.equal((await state()).events.at(-1).phase, 'Stop unconfirmed');
  const config = join(root, 'sidework-app.json');
  const manifest = JSON.parse(await readFile(config));
  await writeFile(config, JSON.stringify({...manifest, image: 'node:24-alpine'}));
  await registerApp(root);
  await rejectOpen();
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop']);
  await toggle('block-stop', false);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal((await state()).status, 'stopped');
});

test('a lost create reply cannot trigger a second dispatch', {timeout: 15_000}, async t => {
  const {toggle, rejectOpen, operations} = await counter(t);
  await toggle('lost-create');
  await rejectOpen();
  await toggle('lost-create', false);
  await rejectOpen();
  assert.deepEqual(await operations(), ['mkdir', 'create']);
});

test('an occupied directory blocks the very first launch', {timeout: 15_000}, async t => {
  const {toggle, rejectOpen, operations} = await counter(t);
  await toggle('occupied');
  await rejectOpen();
  await rejectOpen();
  assert.deepEqual(await operations(), ['mkdir', 'mkdir']);
});

test('stop during a save check cancels the pending app command', {timeout: 15_000}, async t => {
  const {invoke, toggle, operations} = await counter(t);
  await toggle('hold-read');
  const opening = invoke('open');
  for (let i = 0; i < 100; i++) {
    await delay(20);
    if ((await operations().catch(() => [])).includes('reading')) break;
  }
  assert.equal((await operations()).at(-1), 'reading');
  assert.equal(await invoke('stop').ended, 0);
  await toggle('hold-read', false);
  assert.equal(await opening.ended, 0);
  assert.deepEqual(await operations(), ['mkdir', 'create', 'reading', 'stop']);
});

test('a blocked restart does not open the app or claim a restore', {timeout: 15_000}, async t => {
  const {invoke, address, toggle, operations, rejectOpen, state} = await counter(t);
  const first = invoke('open');
  await address(first);
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  await toggle('block-start');
  await rejectOpen();
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop', 'start']);
  assert.ok(!(await state()).events.some(event => event.phase === 'Saved file restored'));
});

test('a new sandbox checks the stopped save before launch and keeps both IDs', {timeout: 15_000}, async t => {
  const {tmp, invoke, address, state, operations} = await counter(t);
  const first = invoke('open');
  const url = await address(first);
  await fetch(url, {method: 'POST'});
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  const stopped = await state();
  const file = join(tmp, 'resource.json');
  const retired = JSON.parse(await readFile(file));
  assert.equal(retired.status, 'stopped');
  await rm(file);
  const second = invoke('open');
  const preview = await address(second);
  const replacement = JSON.parse(await readFile(file));
  assert.notEqual(retired.id, replacement.id);
  assert.deepEqual(replacement.mounts, retired.mounts);
  assert.equal(await (await fetch(preview)).text(), '1');
  const before = stopped.events.at(-1);
  assert.equal(before.sandboxId, retired.id);
  assert.equal(before.sha256, stopped.saveDigest);
  const after = (await state()).events.slice(stopped.events.length);
  assert.deepEqual(after.map(event => event.phase), [
    'Open requested', 'Sandbox launched', 'Save checked before launch', 'Saved file restored', 'Private preview opened',
  ]);
  assert.equal(after[2].sha256, before.sha256);
  for (const event of after.slice(1)) assert.equal(event.sandboxId, replacement.id);
  assert.equal(await (await fetch(preview, {method: 'POST'})).text(), '2');
  await invoke('stop').ended;
  assert.equal(await second.ended, 0);
  assert.notEqual((await state()).saveDigest, before.sha256);
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop', 'create', 'run', 'stop']);
});

test('a dropped digest cannot turn a changed save into a first save', {timeout: 15_000}, async t => {
  const {tmp, dir, invoke, address, state, rejectOpen, operations} = await counter(t);
  const first = invoke('open');
  await fetch(await address(first), {method: 'POST'});
  await invoke('stop').ended;
  await first.ended;
  const damaged = await state();
  delete damaged.saveDigest;
  await writeFile(join(dir, 'state.json'), JSON.stringify(damaged));
  await writeFile(join(tmp, 'save.txt'), '0');
  await rejectOpen();
  assert.equal((await operations()).filter(op => op === 'run').length, 1);
});

test('the stopped digest covers a write completed during shutdown', {timeout: 15_000}, async t => {
  const {invoke, address, state, toggle} = await counter(t);
  await toggle('write-on-stop');
  const first = invoke('open');
  await fetch(await address(first), {method: 'POST'});
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  assert.equal((await state()).saveDigest, createHash('sha256').update('2').digest('hex'));
  const second = invoke('open');
  assert.equal(await (await fetch(await address(second))).text(), '2');
  await invoke('stop').ended;
  assert.equal(await second.ended, 0);
});

test('a failed sandbox reply cannot start the app', {timeout: 15_000}, async t => {
  const {toggle, rejectOpen, operations} = await counter(t);
  await toggle('failed');
  await rejectOpen();
  assert.ok(!(await operations()).includes('run'));
});

test('a create reply reusing the retired ID is rejected', {timeout: 15_000}, async t => {
  const {tmp, invoke, address, state, rejectOpen, operations} = await counter(t);
  const first = invoke('open');
  await address(first);
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  await rm(join(tmp, 'resource.json'));
  await writeFile(join(tmp, 'repeated-id'), (await state()).sandboxId);
  await rejectOpen();
  assert.equal((await operations()).filter(op => op === 'run').length, 1);
});

test('cancelling during directory creation keeps the exclusive reservation for retry', {timeout: 15_000}, async t => {
  const {invoke, address, toggle, operations} = await counter(t);
  await toggle('hold-mkdir');
  const opening = invoke('open');
  for (let i = 0; i < 100; i++) {
    await delay(20);
    if ((await operations().catch(() => [])).includes('mkdir')) break;
  }
  assert.equal((await operations()).at(-1), 'mkdir');
  await invoke('stop').ended;
  await toggle('hold-mkdir', false);
  assert.equal(await opening.ended, 0);
  await toggle('occupied');
  const next = invoke('open');
  await address(next);
  await invoke('stop').ended;
  assert.equal(await next.ended, 0);
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop']);
});

test('two copied registrations racing after discovery cannot start two writers', {timeout: 15_000}, async t => {
  const {tmp, root, invoke, address, toggle, operations} = await counter(t);
  const first = invoke('open');
  await address(first);
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  const library = join(tmp, 'copy');
  await cp(join(tmp, 'library'), library, {recursive: true});
  const config = join(root, 'sidework-app.json');
  const manifest = JSON.parse(await readFile(config));
  await writeFile(config, JSON.stringify({...manifest, image: 'node:24-alpine'}));
  await registerApp(root);
  await toggle('barrier');
  const copies = [join(tmp, 'library'), library];
  const pair = copies.map(dir => invoke('open', dir));
  for (let i = 0; i < 150; i++) {
    if ((await operations()).filter(op => op === 'listed').length === 2) break;
    await delay(20);
  }
  assert.equal((await operations()).filter(op => op === 'listed').length, 2);
  await toggle('barrier', false);
  const results = await Promise.all(pair.map(call => call.ready));
  const winner = results.findIndex(reply => reply.type === 'preview-ready');
  assert.equal(results.filter(reply => reply.type === 'preview-ready').length, 1);
  assert.equal((await operations()).filter(op => op === 'run').length, 2);
  await invoke('stop', copies[winner]).ended;
  assert.equal(await pair[winner].ended, 0);
  assert.equal(await pair[1 - winner].ended, 1);
});

test('standalone stop after a crash reads the quiescent save and allows a safe retry', {timeout: 15_000}, async t => {
  const {invoke, address, state} = await counter(t);
  const first = invoke('open');
  await fetch(await address(first), {method: 'POST'});
  first.child.kill('SIGKILL');
  await first.ended;
  assert.equal(await invoke('stop').ended, 0);
  assert.equal((await state()).saveDigest, createHash('sha256').update('1').digest('hex'));
  const retry = invoke('open');
  assert.equal(await (await fetch(await address(retry))).text(), '1');
  await invoke('stop').ended;
  assert.equal(await retry.ended, 0);
});

for (const fault of ['block-run', 'rewrite-on-run']) {
  test(fault + ' after a matching preflight cannot claim a restored preview', {timeout: 15_000}, async t => {
    const {invoke, address, state, toggle, rejectOpen} = await counter(t);
    const first = invoke('open');
    await fetch(await address(first), {method: 'POST'});
    await invoke('stop').ended;
    assert.equal(await first.ended, 0);
    const original = (await state()).saveDigest;
    await toggle(fault);
    await rejectOpen();
    const failed = await state();
    assert.equal(failed.saveDigest, original);
    assert.ok(failed.events.some(event => event.phase === 'Save checked before launch'));
    assert.ok(!failed.events.some(event => event.phase === 'Saved file restored'));
  });
}

test('a lost reply after reserving a save can release only its own reservation', {timeout: 15_000}, async t => {
  const {tmp, toggle, invoke, rejectOpen, address, operations, state} = await counter(t);
  await toggle('lost-claim');
  await rejectOpen();
  await toggle('lost-claim', false);
  await rejectOpen();
  assert.deepEqual(await operations(), ['mkdir']);
  assert.match((await state()).events.at(-1).detail, /Stop app/);
  assert.equal(await invoke('stop').ended, 0);
  const retry = invoke('open');
  await address(retry);
  await invoke('stop').ended;
  assert.equal(await retry.ended, 0);
  const foreign = join(tmp, '.sidework-writer', 'other-library');
  await mkdir(foreign, {recursive: true});
  await rejectOpen();
  await invoke('stop').ended;
  await writeFile(join(foreign, 'intact'), 'untouched');
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop']);
});

test('an in-flight copy cannot release the reservation that the original launcher awaits', {timeout: 15_000}, async t => {
  const {tmp, invoke, toggle, operations, address} = await counter(t);
  await toggle('hold-claim');
  const first = invoke('open');
  for (let i = 0; i < 150; i++) {
    if ((await operations().catch(() => [])).includes('reserved')) break;
    await delay(20);
  }
  assert.equal((await operations()).at(-1), 'reserved');
  const other = join(tmp, 'snapshot');
  await cp(join(tmp, 'library'), other, {recursive: true});
  assert.equal(await invoke('stop', other).ended, 1);
  await toggle('hold-claim', false);
  await address(first);
  assert.equal(await invoke('stop', other).ended, 1);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal(await first.ended, 0);
  assert.equal((await operations()).filter(op => op === 'stop').length, 1);
});

test('retry after a lost release reply does not stop a newer writer or adopt later data', {timeout: 15_000}, async t => {
  const {tmp, invoke, toggle, operations, address, state} = await counter(t);
  await toggle('lost-release');
  const first = invoke('open');
  await fetch(await address(first), {method: 'POST'});
  await invoke('stop').ended;
  assert.equal(await first.ended, 1);
  assert.equal((await state()).events.at(-1).phase, 'Save lock held');
  await toggle('lost-release', false);
  const foreign = join(tmp, '.sidework-writer', 'other-library');
  await mkdir(foreign, {recursive: true});
  await writeFile(join(tmp, 'save.txt'), '2');
  assert.equal(await invoke('stop').ended, 0);
  assert.equal((await state()).saveDigest, createHash('sha256').update('1').digest('hex'));
  assert.equal((await state()).status, 'stopped');
  assert.equal((await operations()).filter(op => op === 'stop').length, 1);
  await writeFile(join(foreign, 'intact'), 'untouched');
});

test('a failed final Disk read keeps the reservation until Stop can check the save', {timeout: 15_000}, async t => {
  const {invoke, toggle, state, rejectOpen, address, operations} = await counter(t);
  await toggle('fail-final-read');
  const first = invoke('open');
  await fetch(await address(first), {method: 'POST'});
  await invoke('stop').ended;
  assert.equal(await first.ended, 1);
  const held = await state();
  assert.match(held.events.at(-1).detail, /Retry Stop/);
  assert.ok(held.writer?.token);
  assert.equal(held.saveDigest, undefined);
  await rejectOpen();
  assert.equal(await invoke('stop').ended, 1);
  assert.equal((await state()).writer.token, held.writer.token);
  await toggle('fail-final-read', false);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal((await state()).saveDigest, createHash('sha256').update('1').digest('hex'));
  assert.deepEqual(await operations(), ['mkdir', 'create', 'run', 'stop']);
  const retry = invoke('open');
  assert.equal(await (await fetch(await address(retry))).text(), '1');
  await invoke('stop').ended;
  assert.equal(await retry.ended, 0);
});

test('removing the save setting cannot sign a previous save or silently trust a later one', {timeout: 15_000}, async t => {
  const {root, invoke, address, state, rejectOpen} = await counter(t);
  const manifest = join(root, 'sidework-app.json');
  const original = JSON.parse(await readFile(manifest));
  const first = invoke('open');
  await fetch(await address(first), {method: 'POST'});
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  const digest = (await state()).saveDigest;
  await writeFile(manifest, JSON.stringify({...original, saveFile: null}));
  await registerApp(root);
  const untracked = invoke('open');
  assert.equal(await (await fetch(await address(untracked), {method: 'POST'})).text(), '2');
  await invoke('stop').ended;
  assert.equal(await untracked.ended, 0);
  assert.equal((await state()).events.at(-1).sha256, undefined);
  await writeFile(manifest, JSON.stringify(original));
  await registerApp(root);
  await rejectOpen();
  assert.equal((await state()).saveDigest, digest);
});

test('Open cannot reuse a live tunnel after Stop was accepted', {timeout: 15_000}, async t => {
  const {invoke, address, toggle, operations, state} = await counter(t);
  const first = invoke('open');
  await address(first);
  await toggle('hold-read');
  while (!(await operations()).includes('reading')) await delay(25);
  assert.equal(await invoke('stop').ended, 0);
  const duplicate = invoke('open');
  assert.equal((await duplicate.ready).type, 'preview-error');
  await toggle('hold-read', false);
  assert.equal(await first.ended, 0);
  assert.equal((await state()).status, 'stopped');
  const later = invoke('open');
  await address(later);
  await invoke('stop').ended;
  assert.equal(await later.ended, 0);
  assert.equal((await operations()).filter(op => op === 'create').length, 1);
});

test('switching between two pending apps reuses the first launch when returning', {timeout: 15_000}, async t => {
  const a = await counter(t);
  const b = await counter(t, a.library);
  async function pending(app) {
    await app.toggle('hold-read');
    const call = app.invoke('open');
    while (!(await app.operations().catch(() => [])).includes('reading')) await delay(20);
    return call;
  }

  const first = await pending(a);
  const second = await pending(b);
  const again = a.invoke('open');
  await b.toggle('hold-read', false);
  const bUrl = await b.address(second);
  await a.toggle('hold-read', false);
  const aUrl = await a.address(first);
  assert.equal(await a.address(again), aUrl);
  assert.equal(await again.ended, 0);
  assert.notEqual(aUrl, bUrl);
  assert.notEqual((await a.state()).owner, (await b.state()).owner);
  assert.equal(await (await fetch(aUrl, {method: 'POST'})).text(), '1');
  assert.equal(await (await fetch(bUrl)).text(), '0');
  await a.invoke('stop').ended;
  assert.equal(await first.ended, 0);
  assert.equal(await (await fetch(bUrl, {method: 'POST'})).text(), '1');
  await b.invoke('stop').ended;
  assert.equal(await second.ended, 0);
  for (const app of [a, b]) {
    assert.deepEqual(await app.operations(), ['mkdir', 'create', 'reading', 'run', 'stop']);
    assert.equal((await app.state()).status, 'stopped');
  }
});

test('a copied pre-reservation library cannot stop a newer preview', {timeout: 15_000}, async t => {
  const {dir, library, tmp, invoke, address, state, toggle, operations} = await counter(t);
  const first = invoke('open');
  await fetch(await address(first), {method: 'POST'});
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);

  const legacy = await state();
  for (const key of ['directoryReady', 'stopVersion', 'sandboxId']) delete legacy[key];
  legacy.events = legacy.events.map(({phase, detail, time}) => ({phase, detail, time}));
  await writeFile(join(dir, 'state.json'), JSON.stringify(legacy));
  const copy = join(tmp, 'old-library');
  await cp(library, copy, {recursive: true});
  await toggle('hold-read');
  const active = invoke('open');
  for (let i = 0; i < 150 && !(await operations()).includes('reading'); i++) await delay(20);
  assert.equal((await operations()).at(-1), 'reading');
  assert.equal(await invoke('open', copy).ended, 1);
  assert.equal(await invoke('stop', copy).ended, 1);
  assert.equal(JSON.parse(await readFile(join(tmp, 'resource.json'))).status, 'running');
  await toggle('hold-read', false);
  assert.equal(await (await fetch(await address(active))).text(), '1');
  await invoke('stop').ended;
  assert.equal(await active.ended, 0);
  assert.equal((await operations()).filter(op => op === 'stop').length, 2);
});

test('cancelling after a reservation and losing the release reply still allows Stop', {timeout: 15_000}, async t => {
  const {invoke, toggle, state, operations, address} = await counter(t);
  await toggle('hold-claim');
  await toggle('lost-release');
  const first = invoke('open');
  for (let i = 0; i < 150; i++) {
    if ((await operations().catch(() => [])).includes('reserved')) break;
    await delay(20);
  }
  assert.equal((await operations()).at(-1), 'reserved');
  await invoke('stop').ended;
  await toggle('hold-claim', false);
  assert.equal(await first.ended, 1);
  await toggle('lost-release', false);
  assert.equal(await invoke('stop').ended, 0);
  assert.equal((await state()).writer, undefined);
  assert.deepEqual(await operations(), ['mkdir', 'reserved']);
  const next = invoke('open');
  await address(next);
  await invoke('stop').ended;
  assert.equal(await next.ended, 0);
});

for (const stage of ['partial-claim', 'lost-claim', 'partial-release']) {
  test(stage + ' cannot silently discard an unowned empty reservation', {timeout: 15_000}, async t => {
    const {tmp, invoke, state, toggle, rejectOpen, address} = await counter(t);
    if (stage === 'partial-release') {
      const run = invoke('open');
      await address(run);
      await toggle(stage);
      await invoke('stop').ended;
      assert.equal(await run.ended, 1);
    } else {
      await toggle('partial-claim');
      if (stage === 'lost-claim') await toggle(stage);
      await rejectOpen();
      await toggle('partial-claim', false);
    }
    if (stage !== 'partial-claim') await toggle(stage, false);
    assert.equal(await invoke('stop').ended, 1);
    assert.match((await state()).events.at(-1).detail, /incomplete.*Disk/i);
    const reservation = join(tmp, '.sidework-writer');
    assert.deepEqual(await readdir(reservation), []);
    await rejectOpen();
    // Only this test knows that no other process could be between its two mkdirs.
    await rmdir(reservation);
    assert.equal(await invoke('stop').ended, 0);
    const retry = invoke('open');
    await address(retry);
    await invoke('stop').ended;
    assert.equal(await retry.ended, 0);
  });
}
