import assert from 'node:assert/strict';
import {fork} from 'node:child_process';
import {mkdtemp, mkdir, readFile, realpath, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {registerApp} from '../registry.mjs';

async function counter(t) {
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
  process.env.SIDEWORK_DATA_DIR = join(tmp, 'library');
  t.after(() => {
    if (oldLibrary === undefined) delete process.env.SIDEWORK_DATA_DIR;
    else process.env.SIDEWORK_DATA_DIR = oldLibrary;
  });
  const app = await registerApp(root);
  const env = {...process.env, TEST_CLOUD: tmp, ARCHIL_REGION: 'test', ARCHIL_DISK_ID: 'local',
    ARCHIL_API_KEY: 'fixture', SIDEWORK_ARCHIL_MODULES: sdk};
  const state = async () => JSON.parse(await readFile(join(app.dir, 'state.json')));
  const entrypoint = fileURLToPath(new URL('../archil.mjs', import.meta.url));
  function invoke(action) {
    const child = fork(entrypoint, [action, root], {env, silent: true, execArgv: []});
    launched.add(child);
    const ended = new Promise(resolve => child.once('exit', code => {launched.delete(child); resolve(code);}));
    const ready = new Promise(resolve => child.once('message', resolve));
    return {ended, ready};
  }
  async function address(call) {
    const message = await Promise.race([call.ready, call.ended.then(() => null)]);
    assert.equal(message?.type, 'preview-ready', JSON.stringify(await state()));
    return message.url;
  }

  return {root, tmp, invoke, address, state};
}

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
  const {invoke, address, state, tmp} = await counter(t);
  const first = invoke('open');
  const url = await address(first);
  assert.equal(await (await fetch(url, {method: 'POST'})).text(), '1');
  await invoke('stop').ended;
  assert.equal(await first.ended, 0);
  const {saveDigest} = await state();
  const save = join(tmp, 'save.txt');
  await writeFile(save, '0');
  for (let attempt = 0; attempt < 2; attempt++) {
    const rejected = invoke('open');
    assert.equal((await rejected.ready).type, 'preview-error');
    assert.equal(await rejected.ended, 1);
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
