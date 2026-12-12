import { createHash, randomUUID } from 'node:crypto';
import { readFile, writeFile, mkdir, readdir, realpath, rename, rm, stat } from 'node:fs/promises';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';

function library() {
  const base = process.env.SIDEWORK_DATA_DIR || join(process.env.XDG_DATA_HOME || join(homedir(), '.local', 'share'), 'sidework');
  return join(base, 'apps');
}

function hash(data) {
  return createHash('sha256').update(data).digest('hex');
}

function validatePath(value) {
  if (typeof value !== 'string' || !value.split('/').every(part => /^[A-Za-z0-9_@+-][A-Za-z0-9_.@+ -]*$/.test(part))) {
    throw new Error('List ordinary relative file names in sidework-app.json.');
  }
  return value;
}

function config(input) {
  const { name, image, command, port, files, saveEnv = 'SIDEWORK_SAVE_DIR', saveFile } = input;
  if (typeof name !== 'string' || !name.trim() || /[\x00-\x1f\x7f]/.test(name)) throw new Error('Choose a visible app name.');
  if (typeof image !== 'string' || !image.trim() || typeof command !== 'string' || !command.trim()) throw new Error('Declare a runtime image and start command.');
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Declare a valid app port.');
  if (!Array.isArray(files) || !files.length || new Set(files).size !== files.length) throw new Error('List each app file once.');
  if (!/^[A-Z][A-Z0-9_]*$/.test(saveEnv) || ['HOST', 'PORT', 'PATH'].includes(saveEnv)) throw new Error('Choose a dedicated save-directory environment variable.');
  return { name: name.trim(), image, command, port, files: files.map(validatePath), saveEnv, saveFile: saveFile == null ? null : validatePath(saveFile) };
}

async function readProjectFile(root, file) {
  const path = join(root, file);
  if (await realpath(path) !== path || !(await stat(path)).isFile()) throw new Error('Choose regular files inside the project folder.');
  return readFile(path);
}

export async function registerApp(folder) {
  const root = await realpath(resolve(folder));
  const manifest = config(JSON.parse(await readProjectFile(root, 'sidework-app.json')));
  const id = hash(root);
  const dir = join(library(), id);
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const stage = join(dir, '.import-' + randomUUID());
  const pointer = join(dir, '.record-' + randomUUID());
  await mkdir(stage, { mode: 0o700 });
  try {
    const digests = [];
    for (const file of manifest.files) {
      const bytes = await readProjectFile(root, file);
      digests.push(hash(bytes));
      const to = join(stage, file);
      await mkdir(dirname(to), { recursive: true, mode: 0o700 });
      await writeFile(to, bytes, { mode: 0o600, flag: 'wx' });
    }
    const version = hash(JSON.stringify([manifest, digests]));
    try { await rename(stage, join(dir, version)); }
    catch (error) { if (!['EEXIST', 'ENOTEMPTY'].includes(error.code)) throw error; }
    const app = { ...manifest, root, id, version };
    await writeFile(pointer, JSON.stringify(app), { mode: 0o600, flush: true });
    await rename(pointer, join(dir, 'app.json'));
    return { ...app, dir, sourceDir: join(dir, version) };
  } finally {
    await rm(stage, { recursive: true, force: true });
    await rm(pointer, { force: true });
  }
}

async function registered(id) {
  const dir = join(library(), id);
  const app = JSON.parse(await readFile(join(dir, 'app.json'), 'utf8'));
  if (hash(app.root) !== id || !/^[a-f0-9]{64}$/.test(app.version)) throw new Error('Invalid registered app.');
  return { ...app, dir, sourceDir: join(dir, app.version) };
}

export async function getApp(root) {
  return registered(hash(resolve(root)));
}

export async function listApps(onSkipped = () => {}) {
  let skipped = 0;
  let entries;
  try { entries = await readdir(library()); }
  catch (error) { if (error.code === 'ENOENT') return []; throw error; }
  const rows = await Promise.all(entries.filter(id => /^[a-f0-9]{64}$/.test(id)).map(async id => {
    let app;
    try { app = await registered(id); }
    catch (error) {
      if (error.code !== 'ENOENT') skipped++;
      return null;
    }
    let state = { status: 'ready', url: null, events: [] };
    try { state = JSON.parse(await readFile(join(app.dir, 'state.json'), 'utf8')); }
    catch (error) { if (error.code !== 'ENOENT') state = { status: 'error', url: null, events: [] }; }
    // Missing history is normal for a new app. Keep explicit nulls for the history validator.
    const { events = [] } = state;
    // A preview URL points to the owning process's private, local tunnel.
    if (['running', 'starting'].includes(state.status) && Number.isSafeInteger(state.ownerPid) && state.ownerPid > 0) {
      try { process.kill(state.ownerPid, 0); }
      catch (error) {
        if (error.code === 'ESRCH') return { ...app, status: 'error', url: null, events };
        if (error.code !== 'EPERM') throw error;
      }
    }
    return { ...app, status: state.status, url: state.url, events };
  }));
  onSkipped(skipped);
  return rows.filter(Boolean).sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
}
