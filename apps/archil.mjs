import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { readFile, writeFile, mkdir, rename, stat } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { getApp } from './registry.mjs';

const [action, root, expectedVersion] = process.argv.slice(2);
assert.ok(['open', 'stop'].includes(action) && root, 'Use open or stop followed by a registered project folder');
const app = await getApp(root);
// Open uses this one immutable registration snapshot, even if the folder is registered again.
if (action === 'open' && expectedVersion !== undefined && expectedVersion !== app.version) {
  const message = 'App changed. Review it in Projects and open again.';
  if (process.connected) await new Promise(done => process.send({type: 'preview-error', message}, done));
  else console.error(message);
  process.exit(1);
}
await mkdir(app.dir, {recursive: true, mode: 0o700});
const statePath = join(app.dir, 'state.json');
const hash = value => createHash('sha256').update(value).digest('hex');
const quote = value => "'" + value.replaceAll("'", "'\\''") + "'";

async function readJson(path) {
  try {
    return JSON.parse(await readFile(path, 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

async function publish(path, value) {
  const temporary = path + '.' + randomUUID();
  await writeFile(temporary, JSON.stringify(value) + '\n', {mode: 0o600, flush: true});
  await rename(temporary, path);
}

function notifyUI(message) {
  if (!process.connected) return;
  process.send(message, () => {
    if (process.connected) process.disconnect();
  });
}

async function healthy(url) {
  if (!url || new URL(url).hostname !== '127.0.0.1') return false;
  const response = await fetch(url, {signal: AbortSignal.timeout(1500), redirect: 'manual'}).catch(() => null);
  const ready = Boolean(response && response.status >= 200 && response.status < 400);
  await response?.body?.cancel();
  return ready;
}

async function reuseTunnel() {
  if (!process.send && expectedVersion === undefined) return;
  const matches = state => expectedVersion === undefined || state.writer?.version === expectedVersion;
  function unavailable(message) {
    if (process.send) notifyUI({type: 'preview-error', message});
    else console.error(message);
    if (expectedVersion !== undefined) process.exitCode = 1;
  }
  let observed = null;
  const deadline = Date.now() + 75_000;
  while (Date.now() < deadline && (!process.send || process.connected)) {
    const state = await readJson(statePath);
    if (state?.status === 'running' && state.stopVersion !== readVersion.get().version) break;
    if (state?.status === 'running' && !matches(state)) {
      return unavailable('App changed. Stop the previous preview before opening this version.');
    }
    if (state?.status === 'running' && await healthy(state.url)) {
      const latest = await readJson(statePath);
      if (latest.generation === state.generation && latest.status === 'running' && latest.url === state.url &&
          latest.stopVersion === readVersion.get().version && matches(latest)) {
        notifyUI({type: 'preview-ready', url: latest.url});
        return;
      }
    }
    if (!process.send) break;
    if (observed && state?.generation === observed && ['error', 'stopped'].includes(state.status)) break;
    observed = state?.generation;
    await delay(300);
  }
  unavailable('The active private preview did not become available. Retry Open app.');
}

// The counter makes Stop durable even when it arrives before the opening
// process has published its first state. A later Open takes a fresh baseline.
const commands = new DatabaseSync(join(app.dir, 'commands.sqlite'));
commands.exec('PRAGMA busy_timeout = 3000; CREATE TABLE IF NOT EXISTS stops (id INTEGER PRIMARY KEY, version INTEGER NOT NULL)');
commands.exec('INSERT OR IGNORE INTO stops VALUES (1, 0)');
if (action === 'stop') commands.exec('UPDATE stops SET version = version + 1 WHERE id = 1');
const readVersion = commands.prepare('SELECT version FROM stops WHERE id = 1');
const firstVersion = readVersion.get().version;

// SQLite releases this OS-backed lock if the launcher dies. A second launcher
// must never open a competing tunnel or stop a different generation's preview.
const lock = new DatabaseSync(join(app.dir, 'lifecycle.sqlite'));
let ownsLock = false;
try {
  lock.exec('BEGIN IMMEDIATE');
  ownsLock = true;
} catch (error) {
  if (error.errcode !== 5) throw error;
}
try {
  if (ownsLock) {
    if (action === 'open' || readVersion.get().version === firstVersion) await run();
  } else if (action === 'open') {
    await reuseTunnel();
  }
} finally {
  lock.close();
  commands.close();
}

async function run() {
  const state = (await readJson(statePath)) || {status: 'stopped', events: []};
  if (action === 'stop' && state.status === 'stopped' && !state.writer) return;
  const generation = randomUUID();
  state.generation = generation;
  state.stopVersion = firstVersion;
  state.ownerPid = process.pid;
  state.owner = state.owner || randomUUID();
  state.url = null;
  let cancelled = false;
  const cancel = () => { cancelled = true; };
  process.once('SIGINT', cancel);
  process.once('SIGTERM', cancel);
  const stopRequested = () => cancelled || readVersion.get().version !== firstVersion;
  async function record(phase, detail, status, sha256) {
    if (status) state.status = status;
    state.events.push({phase, detail, time: new Date().toISOString(), sandboxId: sandbox?.id, sha256});
    await publish(statePath, state);
  }
  const {ARCHIL_REGION, ARCHIL_DISK_ID} = process.env;
  let stage = 'configure Archil credentials, region, Disk and SDK';
  let sandbox, tunnel, archil, disk, errored = false;
  // Capture the recorded name even if the manifest changed since launch.
  const name = action === 'stop' && state.sandboxName ? state.sandboxName
    : 'sw-app-' + hash(state.owner + '\n' + app.image).slice(0, 20);
  const subdirectory = 'sidework/apps/' + hash(state.owner).slice(0, 24);
  const remoteSave = '/mnt/app-data';
  const diskSave = '/mnt/archil/' + subdirectory;
  const writer = diskSave + '/.sidework-writer';
  const {dev, ino, birthtimeNs} = await stat(app.dir, {bigint: true});
  const library = hash([app.dir, dev, ino, birthtimeNs].join('/'));
  // An empty parent can belong to a different launcher between mkdirs.
  // Never remove it without finding our token inside it.
  async function checkReservation() {
    const path = quote(writer);
    const probe = await disk.exec('if test -d ' + path + '; then test -n "$(ls -A -- ' + path + ')"; fi');
    if (probe.exitCode !== 0) throw new Error('Incomplete save reservation');
  }
  async function releaseWriter(outcome = 'cancelled') {
    const recovering = state.writer.claiming || state.writer.releasing;
    if (!state.writer.releasing) {
      state.writer.releasing = outcome;
      await publish(statePath, state);
    }
    const token = state.writer.token;
    assert.match(token, /^[0-9a-f-]{36}$/);
    const own = quote(writer + '/' + token);
    const release = 'rmdir -- ' + own + ' && rmdir -- ' + quote(writer);
    const result = await disk.exec('if test -d ' + own + '; then ' + release + '; fi');
    assert.equal(result.exitCode, 0);
    if (recovering) await checkReservation();
    delete state.writer;
  }
  const opts = {timeoutSeconds: 15};
  function verifySandbox(item, expectedId) {
    assert.ok(item && item.name === name && item.labels?.sidework === state.owner);
    assert.match(item.id, /^[a-zA-Z0-9_-]{6,128}$/);
    if (expectedId) assert.equal(item.id, expectedId);
    assert.equal(item.mounts.length, 1);
    const [mount] = item.mounts;
    assert.ok(mount.diskId === ARCHIL_DISK_ID && mount.path === remoteSave &&
      mount.subdirectory === subdirectory && !mount.readOnly);
    return item;
  }
  async function findSandbox() {
    const owned = await archil.sandboxes.list({labels: {sidework: state.owner}});
    const candidates = owned.filter(item => item.name === name);
    assert.ok(candidates.length <= 1);
    if (action === 'open' || state.writer?.claiming) {
      // Re-registering an image changes the sandbox name but shares the save.
      assert.ok(owned.every(item => item.status === 'stopped'), 'A previous sandbox may still be running');
    }
    if (!candidates.length) return;
    return verifySandbox(candidates[0], state.sandboxName === name ? state.sandboxId : null);
  }
  async function stopSandbox() {
    await sandbox.refresh();
    verifySandbox(sandbox, state.sandboxId);
    if (sandbox.status !== 'stopped') await sandbox.stop();
    await sandbox.refresh();
    verifySandbox(sandbox, state.sandboxId);
    assert.equal(sandbox.status, 'stopped');
  }
  async function readDigest(target, folder) {
    const file = quote(folder + '/' + app.saveFile);
    const result = await target.exec('if test -f ' + file + '; then test "$(realpath -- ' +
      file + ')" = ' + file + ' && sha256sum < ' + file + '; fi', target === sandbox ? opts : undefined);
    assert.equal(result.exitCode, 0, 'Could not inspect saved file on Disk');
    if (!result.stdout.trim()) return;
    assert.match(result.stdout.trim(), /^[a-f0-9]{64}  -$/);
    return result.stdout.trim().slice(0, 64);
  }
  async function observeSave(mode) {
    if (!app.saveFile) return;
    const restoring = mode === 'restore';
    const digest = mode === 'stopped'
      ? await readDigest(disk, diskSave)
      : await readDigest(sandbox, remoteSave);
    if (!digest) {
      assert.ok(!state.saveDigest, 'Previously verified save is missing');
      return;
    }
    const prior = state.saveDigest;
    if (restoring && prior !== digest) throw new Error('Saved file changed while stopped');
    if (prior === digest && !restoring) return;
    const detail = app.saveFile + ' · SHA-256 ' + digest;
    if (restoring) {
      await record('Save checked before launch', detail, undefined, digest);
      return digest;
    }
    state.saveDigest = digest;
    await record(prior ? 'Saved progress changed' : 'Save observed on Disk', detail, undefined, digest);
  }
  try {
    await record(action === 'open' ? 'Open requested' : 'Stop requested', app.name, 'starting');
    const keyPath = process.env.SIDEWORK_ARCHIL_KEY_FILE;
    const apiKey = process.env.ARCHIL_API_KEY || (keyPath ? (await readFile(keyPath, 'utf8')).trim() : '');
    assert.ok(apiKey && ARCHIL_REGION && ARCHIL_DISK_ID);
    const sdk = resolve(process.env.SIDEWORK_ARCHIL_MODULES || process.env.SNAKE_ARCHIL_MODULES ||
      fileURLToPath(new URL('./node_modules/', import.meta.url)));
    const {Archil} = await import(pathToFileURL(join(sdk, 'disk/dist/index.mjs')));
    const {forwardPort} = await import(pathToFileURL(join(sdk, 'disk/dist/tunnel.mjs')));
    archil = new Archil({apiKey, region: ARCHIL_REGION, timeout: 20, maxThrottleWait: 0});
    stage = 'find the registered sandbox';
    if (state.diskId && (state.diskId !== ARCHIL_DISK_ID || state.region !== ARCHIL_REGION)) {
      throw new Error('Use the original Disk and region for this app');
    }
    if (state.writer && state.writer.library !== library) throw new Error('Stop the preview from its original library');
    if (action === 'open' && state.writer) throw new Error('A previous sandbox may still be running');
    const previousId = state.sandboxId;
    const priorSave = state.events.findLast(event => event?.sha256);
    if (action === 'open' && priorSave && priorSave.sha256 !== state.saveDigest) {
      throw new Error('Saved file receipt is inconsistent');
    }
    if (action === 'stop' && state.writer?.releasing) {
      disk = await archil.disks.get(ARCHIL_DISK_ID);
      assert.equal(disk.id, ARCHIL_DISK_ID);
      const outcome = state.writer.releasing;
      await releaseWriter();
      if (outcome === 'cancelled') await record('Open cancelled', 'No sandbox started', 'stopped');
      else await record('Save lock released', 'Sandbox already stopped', outcome === 'error' ? 'error' : 'stopped');
      return;
    }
    const existing = await findSandbox();
    if (action === 'stop') {
      if (!state.writer?.token) throw new Error('No reservation in this library');
      disk = await archil.disks.get(ARCHIL_DISK_ID);
      assert.equal(disk.id, ARCHIL_DISK_ID);
      if (state.writer.claiming) {
        await releaseWriter();
        return;
      }
      assert.match(state.writer.token, /^[0-9a-f-]{36}$/);
      const owned = await disk.exec('test -d ' + quote(writer + '/' + state.writer.token));
      assert.equal(owned.exitCode, 0, 'The save belongs to another preview');
      assert.ok(existing, 'Could not confirm the recorded sandbox');
      sandbox = existing;
      return;
    }
    const firstOpen = !state.sandboxName;
    state.diskId = ARCHIL_DISK_ID;
    state.region = ARCHIL_REGION;
    if (stopRequested()) return;
    stage = 'prepare the app data directory';
    disk = await archil.disks.get(ARCHIL_DISK_ID);
    assert.equal(disk.id, ARCHIL_DISK_ID);
    assert.ok(!existing || !firstOpen);
    if (firstOpen && !state.directoryReady) {
      const made = await disk.exec('mkdir -p -- /mnt/archil/sidework/apps && mkdir -- ' + quote(diskSave));
      assert.equal(made.exitCode, 0, 'Could not reserve a new Disk directory');
      state.directoryReady = true;
      await publish(statePath, state);
    }
    if (stopRequested()) return;
    // Copies of a library do not share SQLite locks. Only one mkdir can claim the save.
    stage = 'reserve the save for one writer';
    state.writer = {token: generation, library, saveFile: app.saveFile, claiming: true};
    await publish(statePath, state);
    const claim = await disk.exec('mkdir -- ' + quote(writer) + ' && mkdir -- ' + quote(writer + '/' + generation));
    if (claim.exitCode !== 0) {
      await checkReservation();
      delete state.writer;
      throw new Error('Another preview holds the save');
    }
    state.sandboxName = name;
    state.sandboxId = existing?.id;
    delete state.writer.claiming;
    await publish(statePath, state);
    if (stopRequested()) {
      await releaseWriter();
      return;
    }
    if (existing) {
      stage = 'restart the saved sandbox';
      sandbox = existing;
      await sandbox.start();
      verifySandbox(sandbox, state.sandboxId);
      assert.equal(sandbox.status, 'running');
      await record('Sandbox restarted', 'Same sandbox and app data directory');
    } else {
      stage = 'create the private sandbox';
      const created = await archil.sandboxes.create({
        name, labels: {sidework: state.owner}, baseImage: app.image, vcpuCount: 1, memSizeMiB: 1024,
        maxTtlSeconds: 480, idleTtlSeconds: 180, maxConcurrentExecs: 3,
        mounts: [{disk, path: remoteSave, subdirectory, conditional: true}],
      });
      sandbox = verifySandbox(created);
      state.sandboxId = sandbox.id;
      assert.notEqual(sandbox.id, previousId);
      assert.equal(sandbox.status, 'running');
      await record('Sandbox launched', 'Private sandbox ' + name + ' with a project-scoped Disk mount');
    }
    if (stopRequested()) return;
    stage = 'stage the selected app files';
    const cwd = '/opt/sidework/' + app.version;
    assert.match(app.version, /^[a-f0-9]{64}$/);
    for (const file of app.files) {
      const bytes = await readFile(join(app.sourceDir, file));
      if (stopRequested()) return;
      await sandbox.files.uploadFile(bytes, cwd + '/' + file);
    }
    if (stopRequested()) return;
    stage = 'check the save on the mounted Disk';
    const restored = await observeSave('restore');
    if (stopRequested()) return;
    stage = 'start the app and reach its declared port';
    await sandbox.run(app.command, {
      cwd, timeoutSeconds: 420,
      env: {HOST: '0.0.0.0', PORT: String(app.port), [app.saveEnv]: remoteSave},
    });
    if (stopRequested()) return;
    tunnel = await forwardPort(sandbox, app.port, {localPort: 0});
    assert.equal(new URL(tunnel.url).hostname, '127.0.0.1');
    assert.deepEqual(await sandbox.listPorts(), []);
    let ready = false;
    for (let attempt = 0; attempt < 35; attempt++) {
      if (stopRequested()) return;
      ready = await healthy(tunnel.url);
      if (ready) break;
      await delay(400);
    }
    assert.ok(ready, 'App did not respond through the private tunnel');
    if (stopRequested()) return;
    if (restored) {
      stage = 'confirm the save after startup';
      assert.equal(await readDigest(sandbox, remoteSave), restored);
      if (stopRequested()) return;
      await record('Saved file restored', app.saveFile + ' · SHA-256 ' + restored, undefined, restored);
    }
    state.writer.ready = true;
    state.writer.version = app.version;
    state.url = tunnel.url;
    await record('Private preview opened', 'Ready for play through the local tunnel', 'running');
    notifyUI({type: 'preview-ready', url: state.url});
    stage = 'inspect saved progress';
    const deadline = Date.now() + 300_000;
    let nextCheck = Date.now() + 3000;
    while (Date.now() < deadline && !stopRequested()) {
      if (Date.now() >= nextCheck) {
        await observeSave();
        nextCheck = Date.now() + 3000;
      }
      await delay(300);
    }
  } catch (error) {
    errored = true;
    state.url = null;
    let message = 'Could not ' + stage + '.';
    if (error.message === 'Use the original Disk and region for this app' ||
        error.message === 'Stop the preview from its original library' ||
        error.message === 'Saved file receipt is inconsistent' ||
        error.message === 'Saved file changed while stopped' ||
        error.message === 'Previously verified save is missing') message = error.message + '.';
    else if (error.message === 'No reservation in this library') message = 'Stop in the original library. Check older previews in Archil.';
    else if (error.message === 'Incomplete save reservation') message = 'Incomplete save reservation. Check the Disk before retrying Stop app.';
    else if (state.writer?.releasing) message = 'Release unconfirmed. Retry Stop app.';
    else if (state.writer?.claiming) message = 'Save reservation unconfirmed. Retry Stop app.';
    else if (stage === 'reserve the save for one writer') message = 'Save busy. Stop the original preview before retrying.';
    else if (error.message === 'A previous sandbox may still be running') message = 'Stop unconfirmed. Retry Stop app before opening.';
    else if (Number.isInteger(error.status)) message += ' Archil returned HTTP ' + error.status + '.';
    else if (error.code === 'ENOENT' || error.code === 'ERR_MODULE_NOT_FOUND') message += ' A required local file is missing.';
    await record('Preview unavailable', message, 'error');
    notifyUI({type: 'preview-error', message});
    process.exitCode = 1;
  } finally {
    state.url = null;
    await tunnel?.close().catch(() => {});
    try {
      if (!sandbox && stage === 'create the private sandbox') {
        const matches = await archil.sandboxes.list({name, labels: {sidework: state.owner}});
        assert.equal(matches.length, 1);
        sandbox = verifySandbox(matches[0]);
        state.sandboxId = sandbox.id;
      }
      if (sandbox) {
        await stopSandbox();
        const wasRunning = state.writer?.ready;
        if (wasRunning) {
          try {
            assert.equal(state.writer.saveFile, app.saveFile);
            await observeSave('stopped');
          } catch {
            // Another Open must not race a later retry of this final read.
            process.exitCode = 1;
            const reason = state.writer.saveFile === app.saveFile
              ? 'Sandbox stopped. Retry Stop app to verify the save.'
              : 'Restore the original save setting and retry Stop app.';
            await record('Preview unavailable', reason, 'error');
            return;
          }
        }
        if (state.writer?.token) {
          try {
            await releaseWriter(errored ? 'error' : 'stopped');
          } catch {
            await record('Save lock held', 'Sandbox stopped. Retry Stop app to release the save.', 'error');
            process.exitCode = 1;
            return;
          }
        }
        await record('Sandbox stopped', 'Archil confirmed stopped', errored ? 'error' : 'stopped',
          wasRunning && app.saveFile && !errored ? state.saveDigest : undefined);
      } else if (!errored && state.status === 'starting') {
        await record('Open cancelled', 'No sandbox started', 'stopped');
      }
    } catch {
      await record('Stop unconfirmed', 'Archil could not confirm the stop of ' + name + '. Retry Stop app.', 'error');
      process.exitCode = 1;
    }
    process.off('SIGINT', cancel);
    process.off('SIGTERM', cancel);
  }
}
