import {execFile} from 'node:child_process';
import {constants, lstatSync} from 'node:fs';
import {open} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {isDiskId, readDisk, regions} from './archil-cli.mjs';

export const runnerSettings = {
  app: {disk:'ARCHIL_DISK_ID', overrides:['SIDEWORK_ARCHIL_MODULES','SNAKE_ARCHIL_MODULES']},
  job: {disk:'SIDEWORK_ARCHIL_DISK_ID', overrides:['PYTHONHOME','PYTHONPATH']},
};

const outcomes = new Map([
  ['Visible', {checked:true, visible:true}],
  ['Wrong Disk', {checked:true, preserve:true}],
  ['Access denied', {checked:true, preserve:true}],
  ['Unavailable', {checked:true, preserve:true}],
  ['Check failed', {preserve:true}],
  ['Timed out', {preserve:true}],
  ['Missing SDK', {}],
  ['Check key', {}],
]);

export function summarizeRunners(runners) {
  const results = Object.values(runners).map(status => outcomes.get(status));
  return {
    checked: results.filter(result => result?.checked).length,
    visible: results.filter(result => result?.visible).length,
    preserve: results.some(result => result?.preserve),
  };
}

export function runtimeOverrides(runner, env) {
  const overrides = runnerSettings[runner].overrides.filter(key => env[key]);
  if (runner === 'app' && env.ARCHIL_MAX_THROTTLE_WAIT && !Number.isFinite(Number(env.ARCHIL_MAX_THROTTLE_WAIT))) {
    overrides.push('ARCHIL_MAX_THROTTLE_WAIT');
  }
  return overrides;
}

export function privateDisks(env = process.env) {
  const region = env.ARCHIL_REGION;
  if (!regions.includes(region)) return [];
  const ids = new Set(Object.values(runnerSettings).map(settings => env[settings.disk]).filter(isDiskId));
  return [...ids].map(id => ({id, region}));
}

function privateFile(file) {
  if (!file.isFile() || !(file.mode & 0o400)) return 'Check file';
  if (file.uid !== process.getuid() || file.mode & 0o077) return 'Not private';
  return file.size ? 'Private file' : 'Empty';
}

export function keySource(env, runner = 'app') {
  if (env.ARCHIL_API_KEY) return env.ARCHIL_API_KEY.trim() ? 'Environment' : 'Empty env';
  const path = runner === 'app' ? env.SIDEWORK_ARCHIL_KEY_FILE :
    join(env.HOME || homedir(), '.config/sidework/archil-api-key');
  if (!path) return 'Missing';
  try { return privateFile(lstatSync(path)); }
  catch (error) { return runner === 'job' && error.code === 'ENOENT' ? 'Missing' : 'Check file'; }
}

function probe(runner, target, signal, env) {
  if (!env.ARCHIL_REGION) return 'Set region';
  if (env.ARCHIL_REGION !== target.region || !regions.includes(target.region)) return 'Wrong region';
  const {disk:variable} = runnerSettings[runner];
  if (!isDiskId(env[variable])) return 'Set Disk ID';
  if (env[variable] !== target.id) return 'Different Disk';
  const key = keySource(env, runner);
  if (key === 'Missing') return 'Key missing';
  if (key !== 'Private file' && key !== 'Environment') return key;
  const app = runner === 'app';
  if (runtimeOverrides(runner, env).length) return 'Runtime override';
  const childEnv = {HOME:env.HOME, PATH:env.PATH, ARCHIL_REGION:target.region, [variable]:target.id};
  if (key === 'Environment') childEnv.ARCHIL_API_KEY = env.ARCHIL_API_KEY;
  else if (app) childEnv.SIDEWORK_ARCHIL_KEY_FILE = env.SIDEWORK_ARCHIL_KEY_FILE;
  const command = app ? process.execPath : env.SIDEWORK_PYTHON || 'python3';
  const args = app ? [fileURLToPath(import.meta.url)] :
    ['-IB', fileURLToPath(new URL('archil-job-check.py', import.meta.url))];
  signal?.throwIfAborted();
  return new Promise(resolve => {
    execFile(command, args, {env:childEnv, signal, timeout:20_000, killSignal:'SIGKILL', maxBuffer:4096},
      (error, stdout) => {
        if (error?.killed) return resolve('Timed out');
        if (error?.code === 'ENOENT') return resolve('Missing Python');
        resolve(!error && outcomes.has(stdout.trim()) ? stdout.trim() : 'Check failed');
      });
  });
}

export async function checkRunners(target, signal, env = process.env) {
  const [app, job] = await Promise.all(['app', 'job'].map(runner => probe(runner, target, signal, env)));
  signal?.throwIfAborted();
  return {app, job};
}

async function checkApp() {
  const {ARCHIL_API_KEY, SIDEWORK_ARCHIL_KEY_FILE, ARCHIL_DISK_ID, ARCHIL_REGION} = process.env;
  let apiKey = ARCHIL_API_KEY;
  if (!apiKey) {
    const file = await open(SIDEWORK_ARCHIL_KEY_FILE, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
    try {
      const info = await file.stat();
      if (privateFile(info) !== 'Private file' || info.size > 4096) return 'Check key';
      apiKey = (await file.readFile('utf8')).trim();
    } finally { await file.close(); }
  }
  if (!apiKey || /\s/.test(apiKey)) return 'Check key';
  const {Archil} = await import('../apps/node_modules/disk/dist/index.mjs');
  const {forwardPort} = await import('../apps/node_modules/disk/dist/tunnel.mjs');
  if (typeof Archil !== 'function' || typeof forwardPort !== 'function') return 'Missing SDK';
  const client = new Archil({apiKey, region:ARCHIL_REGION});
  const disk = readDisk(await client.disks.get(ARCHIL_DISK_ID), ARCHIL_REGION);
  if (disk.id !== ARCHIL_DISK_ID) return 'Wrong Disk';
  return disk.available ? 'Visible' : 'Unavailable';
}

if (import.meta.main) {
  try { console.log(await checkApp()); }
  catch (error) {
    if (error.code === 'ERR_MODULE_NOT_FOUND') console.log('Missing SDK');
    else if ([401,403].includes(error.status)) console.log('Access denied');
    else if ([408,504].includes(error.status) || [error, error.cause].some(e =>
      e?.name === 'TimeoutError' || e?.code === 'ETIMEDOUT' || e?.code?.endsWith?.('_TIMEOUT'))) {
      console.log('Timed out');
    }
    else console.log('Check failed');
  }
}
