import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { readFile, mkdir, rename, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';

const mode = process.argv[2];
const rounds = Number(process.env.SNAKE_VERIFY_ROUNDS || 1);
assert.ok(Number.isInteger(rounds) && rounds >= 1 && rounds <= 3, 'Use between one and three verification rounds');
const { ARCHIL_API_KEY, ARCHIL_REGION, ARCHIL_DISK_ID, SIDEWORK_DATA_DIR, SNAKE_PROJECT_ROOT } = process.env;
assert.ok(['verify', 'play'].includes(mode), 'Use verify or play');
assert.ok(ARCHIL_API_KEY && ARCHIL_REGION && ARCHIL_DISK_ID && SIDEWORK_DATA_DIR && SNAKE_PROJECT_ROOT,
  'Set the Archil credentials, SIDEWORK_DATA_DIR and SNAKE_PROJECT_ROOT');
const sdk = resolve(process.env.SNAKE_ARCHIL_MODULES || '.archil-sdk/node_modules');
const { Archil } = await import(pathToFileURL(join(sdk, 'disk/dist/index.mjs')));
const { forwardPort } = await import(pathToFileURL(join(sdk, 'disk/dist/tunnel.mjs')));
const archil = new Archil({ apiKey: ARCHIL_API_KEY, region: ARCHIL_REGION });
const tracePath = join(SIDEWORK_DATA_DIR, 'snake-preview.json');
const sessionPath = join(SIDEWORK_DATA_DIR, 'snake-sandbox.json');
await mkdir(SIDEWORK_DATA_DIR, { recursive: true, mode: 0o700 });

async function atomic(path, value) {
  await writeFile(path + '.pending', JSON.stringify(value, null, 2) + '\n', { flush: true, mode: 0o600 });
  await rename(path + '.pending', path);
}
const trace = mode === 'play'
  ? JSON.parse(await readFile(tracePath, 'utf8'))
  : { project: 'Snake', root: resolve(SNAKE_PROJECT_ROOT), status: 'Starting', events: [] };
trace.url = null;
async function record(phase, detail, state) {
  const time = new Date().toISOString();
  if (state) trace.status = state;
  trace.events.push({ phase, detail, time });
  await atomic(tracePath, trace);
  console.log(phase + ' · ' + detail);
}
let sandbox, browser, tunnel, ownsSandbox, failed;
async function openServer() {
  await sandbox.run('node /opt/snake/server.mjs', {
    cwd: '/opt/snake', timeoutSeconds: 360, env: { HOST: '0.0.0.0', PORT: '3000', SNAKE_SAVE: savePath },
  });
  tunnel = await forwardPort(sandbox, 3000, { localPort: 0 });
  assert.equal(new URL(tunnel.url).hostname, '127.0.0.1');
  assert.deepEqual(await sandbox.listPorts(), []);
  for (let attempt = 0; attempt < 30; attempt++) {
    const result = await fetch(new URL('/game', tunnel.url), { signal: AbortSignal.timeout(2000) }).catch(() => null);
    if (result?.ok) return;
    await delay(400);
  }
  throw new Error('Snake did not become ready through the private tunnel');
}
async function stop() {
  trace.url = null;
  await tunnel?.close();
  tunnel = undefined;
  if (sandbox.status !== 'stopped') await sandbox.stop();
  assert.equal(sandbox.status, 'stopped');
}
function gameFrom(page) {
  return page.evaluate(async () => (await fetch('/game')).json());
}

const previous = mode === 'play' ? JSON.parse(await readFile(sessionPath, 'utf8')) : null;
const name = previous?.name || 'sidework-snake-' + randomUUID().slice(0, 8);
assert.match(name, /^sidework-snake-[a-f0-9]{8}$/);
const saveKey = 'sidework/snake/' + name + '/game.json';
const savePath = '/mnt/shared/' + saveKey;
try {
  if (mode === 'verify') {
    await record('Launch requested', 'Prepared Snake project · Node 24');
    const disk = await archil.disks.get(ARCHIL_DISK_ID);
    sandbox = await archil.sandboxes.create({
      name, baseImage: 'node:24-bookworm', vcpuCount: 1, memSizeMib: 1024,
      maxTtlSeconds: 480, idleTtlSeconds: 180, maxConcurrentExecs: 3,
      mounts: [{ disk, path: '/mnt/shared', conditional: true }],
    });
    ownsSandbox = true;
    await atomic(sessionPath, { name });
    for (const file of ['server.mjs', 'index.html']) {
      await sandbox.files.uploadFile(await readFile(new URL(file, import.meta.url)), '/opt/snake/' + file);
    }
    await openServer();
    await record('Playable preview opened', 'Private Mac loopback tunnel');

    const playwright = resolve(process.env.SNAKE_PLAYWRIGHT_MODULE || 'node_modules/playwright/index.mjs');
    const { chromium } = await import(pathToFileURL(playwright));
    browser = await chromium.launch({ channel: process.env.SNAKE_BROWSER || 'chrome' });
    const directions = ['Down', 'Up', 'Right'];
    for (let round = 1; round <= rounds; round++) {
      let context = await browser.newContext();
      let page = await context.newPage();
      await page.goto(tunnel.url);
      if (round > 1) {
        await page.getByRole('button', { name: 'New game' }).click();
        await page.getByText('Moves 0', { exact: true }).waitFor();
      }
      await page.getByRole('button', { name: 'Right', exact: true }).click();
      await page.getByText('Score 1', { exact: true }).waitFor();
      const turn = directions[round - 1];
      await page.keyboard.press('Arrow' + turn);
      await page.getByText('Moves 2', { exact: true }).waitFor();
      await page.getByRole('button', { name: 'Save progress' }).click();
      await page.getByText('Saved · moves 2', { exact: true }).waitFor();
      const saved = await gameFrom(page);
      const persisted = await sandbox.exec('sha256sum ' + savePath);
      assert.equal(persisted.exitCode, 0);
      const digest = createHash('sha256').update(JSON.stringify(saved)).digest('hex');
      assert.equal(persisted.stdout.trim().split(/\s+/)[0], digest);
      await record('Game saved to Archil Disk', `Round ${round} · score ${saved.score} · move ${saved.moves} · heading ${saved.direction}`);
      await context.close();

      await stop();
      await record('Sandbox stopped', 'Archil confirmed stopped', 'Stopped');
      await sandbox.start();
      await openServer();
      await record('Sandbox restarted', 'Same sandbox · new game server');
      context = await browser.newContext();
      page = await context.newPage();
      await page.goto(tunnel.url);
      await page.getByText('Restored · moves 2', { exact: true }).waitFor();
      await page.getByText('Score ' + saved.score, { exact: true }).waitFor();
      assert.deepEqual(await gameFrom(page), saved);
      await record('Saved game restored', `Round ${round} · score ${saved.score} · exact board and revision matched`);
      await page.keyboard.press(turn === 'Right' ? 'ArrowDown' : 'ArrowRight');
      await page.getByText('Moves 3', { exact: true }).waitFor();
      const resumed = await gameFrom(page);
      assert.equal(resumed.moves, 3);
      assert.notEqual(resumed.body[0], saved.body[0]);
      await record('Play continued', `Round ${round} · move 3 · score ${resumed.score}`, 'Restart verified');
      await context.close();
    }
  } else {
    [sandbox] = await archil.sandboxes.list({ name });
    if (!sandbox) throw new Error('The saved sandbox was not found');
    assert.equal(sandbox.status, 'stopped', 'Stop the earlier demo session before reopening');
    ownsSandbox = true;
    await record('Opening saved game', 'Starting the existing sandbox', 'Starting');
    await sandbox.start();
    await openServer();
    trace.url = tunnel.url;
    await record('Private preview opened', 'Ready to play the saved game', 'Playable');
    let finish;
    const ended = new Promise(resolve => { finish = resolve; });
    process.once('SIGINT', finish);
    process.once('SIGTERM', finish);
    const expiry = setTimeout(finish, 300_000);
    await ended;
    clearTimeout(expiry);
  }
} catch (error) {
  failed = true;
  await record('Preview unavailable', 'Check the launcher output for the reason.', 'Preview unavailable');
  throw error;
} finally {
  await browser?.close();
  if (!sandbox && mode === 'verify') {
    [sandbox] = await archil.sandboxes.list({ name }).catch(() => []);
    ownsSandbox = Boolean(sandbox);
  }
  if (sandbox && ownsSandbox) {
    await sandbox.refresh();
    await stop();
    await record('Sandbox stopped', 'Sandbox is inactive', failed ? 'Preview unavailable' : 'Saved · sandbox stopped');
  }
}
