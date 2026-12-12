import {execFile} from 'node:child_process';
import {createHash, randomBytes} from 'node:crypto';
import {fileURLToPath} from 'node:url';

const cli = fileURLToPath(new URL('../apps/node_modules/disk/dist/archil-cli.mjs', import.meta.url));
const version = '1.19.1';

export const regions = ['aws-us-east-1', 'aws-us-west-2', 'aws-eu-west-1', 'gcp-us-central1'];
// The CLI treats other strings as names, which can select a different Disk.
export const isDiskId = id => typeof id === 'string' && /^(dsk|fs)-[a-fA-F\d]{1,64}$/.test(id);

export class SetupError extends Error {}

export function displayName(value, fallback) {
  return typeof value === 'string' && /^[a-z0-9][a-z0-9 ._-]{0,119}$/i.test(value) &&
    !/(?:key-|token-|secret|password|bearer|[a-f\d]{24})/i.test(value) ? value : fallback;
}

function json(text) {
  try { return JSON.parse(text); }
  catch { throw new SetupError('Unreadable Archil reply. Try again.'); }
}

export function readDisk(raw, region) {
  if (!isDiskId(raw?.id) || !raw.organization || typeof raw.organization !== 'string') {
    throw new SetupError('Invalid Disk details. Refresh the list.');
  }
  const provider = String(raw.provider).toLowerCase();
  if (!regions.includes(region) || !region.startsWith(provider + '-') ||
      (raw.region !== region && provider + '-' + raw.region !== region)) {
    throw new SetupError('Wrong region. Check the Disk and regional key.');
  }
  return {id: raw.id, name: displayName(raw.name, 'Disk'), region, organization: raw.organization,
    available: raw.status === 'available'};
}

function invoke(env, args, signal) {
  signal?.throwIfAborted();
  const login = args.at(-1) === 'login';
  const childEnv = {HOME: env.HOME, PATH: '/usr/bin:/bin', NO_COLOR: '1'};
  if (env.XDG_CONFIG_HOME) childEnv.XDG_CONFIG_HOME = env.XDG_CONFIG_HOME;
  return new Promise((resolve, reject) => {
    execFile(process.execPath, [cli, ...args], {
      env: childEnv, signal, timeout: login ? 610_000 : 20_000, killSignal: 'SIGKILL', maxBuffer: 4 * 1024 * 1024,
    }, (error, stdout, stderr) => {
      if (!error) return resolve({stdout, stderr});
      let message = 'Archil unavailable. Check your connection and retry.';
      if (signal?.aborted || /cancelled/i.test(stderr)) message = 'Cancelled. You can stay local.';
      else if (error.killed || /timed out/i.test(stderr)) message = 'Timed out. Try again or stay local.';
      else if (args[0] === '--version') message = 'Install the pinned CLI with npm ci --prefix apps';
      else if (/HTTP 40[13]|Missing API key|permissions must be/i.test(stderr)) message = 'Access denied. Check the regional key or sign in again.';
      else if (/HTTP 404/i.test(stderr)) message = 'Disk unavailable. Check the region and choose again.';
      reject(new SetupError(message));
    });
  });
}

function identity(stderr, profile) {
  // With captured streams whoami writes padded rows to stderr, including a key suffix.
  const fields = new Map();
  for (const line of stderr.trimEnd().split('\n')) {
    if (!line.trim()) continue;
    const row = /^  (Account|Profile|Region|Key) +(.+)$/u.exec(line);
    if (!row || fields.has(row[1])) throw new SetupError('Unexpected account reply. Check the profile.');
    fields.set(row[1], row[2]);
  }
  if (fields.get('Profile') !== profile.name || fields.get('Region') !== profile.region) {
    throw new SetupError('Profile or region changed. Choose again.');
  }
  if (!/^…\S{4}$/u.test(fields.get('Key'))) throw new SetupError('Unexpected key reply. Check the profile.');
  return {
    account: displayName(fields.get('Account'), 'Label unavailable'),
    fingerprint: createHash('sha256').update(stderr.trimEnd()).digest('hex'),
  };
}

export function archilCli({env = process.env, run = (args, signal) => invoke(env, args, signal)} = {}) {
  const identities = new WeakMap();

  function profileConflict() {
    const conflict = ['ARCHIL_API_KEY', 'ARCHIL_PROFILE', 'ARCHIL_BASE_URL', 'ARCHIL_CONSOLE_URL',
      'ARCHIL_DISK_CONFIG_DIR'].find(key => env[key] !== undefined);
    if (conflict) return 'Unset ' + conflict + ' and restart to use profiles.';
    if (env.ARCHIL_REGION && !regions.includes(env.ARCHIL_REGION)) {
      return 'Wrong region. Check ARCHIL_REGION and restart.';
    }
  }

  async function profiles(signal) {
    const conflict = profileConflict();
    if (conflict) throw new SetupError(conflict);
    if ((await run(['--version'], signal)).stdout.trim() !== version) {
      throw new SetupError('CLI version mismatch. Run npm ci --prefix apps');
    }
    const rows = json((await run(['profile', 'list', '-o', 'json'], signal)).stdout);
    if (!Array.isArray(rows) || rows.some(p => typeof p?.name !== 'string') ||
        new Set(rows.map(p => p.name)).size !== rows.length) {
      throw new SetupError('Invalid profile list. Check Archil settings.');
    }
    return rows.filter(p => /^[a-z0-9][a-z0-9_.@-]{0,127}$/i.test(p.name))
      .map(p => ({name: p.name, region: p.region, current: p.current === true, custom: p.baseUrl != null}));
  }

  async function selected(name, signal) {
    const p = (await profiles(signal)).find(item => item.name === name);
    if (!p) throw new SetupError('Profile unavailable. Choose again.');
    if (p.custom) throw new SetupError('Use a public Archil region for this check.');
    if (!regions.includes(p.region) || (env.ARCHIL_REGION && env.ARCHIL_REGION !== p.region)) {
      throw new SetupError('Wrong region. Check ARCHIL_REGION and restart.');
    }
    return p;
  }

  async function commandForProfile(profile, signal) {
    const current = await selected(profile.name, signal);
    if (current.region !== profile.region) throw new SetupError('Region changed. Choose again.');
    return (...args) => run(['--profile', current.name, ...args], signal);
  }

  return {
    profiles, profileConflict,
    async login(signal, onStart) {
      const existing = await profiles(signal);
      const name = 'sidework-' + randomBytes(8).toString('hex');
      if (existing.some(p => p.name === name)) throw new SetupError('Profile already exists. Try again.');
      signal?.throwIfAborted();
      onStart?.();
      await run(['--profile', name, 'login'], signal);
      return selected(name, signal);
    },
    async browse(profile, signal) {
      const command = await commandForProfile(profile, signal);
      const {account, fingerprint} = identity((await command('whoami')).stderr, profile);
      const rows = json((await command('disk', 'list', '-o', 'json')).stdout);
      if (!Array.isArray(rows)) throw new SetupError('Unreadable Disk list. Try again.');
      const disks = rows.map(raw => readDisk(raw, profile.region));
      if (new Set(disks.map(d => d.id)).size !== disks.length) throw new SetupError('Duplicate Disk IDs. Refresh the list.');
      if (identity((await command('whoami')).stderr, profile).fingerprint !== fingerprint) {
        throw new SetupError('Profile changed. Choose again.');
      }
      for (const disk of disks) identities.set(disk, fingerprint);
      return {account, disks};
    },
    async verify(profile, disk, signal) {
      if (!isDiskId(disk.id) || !disk.available) throw new SetupError('Choose an available Disk.');
      const command = await commandForProfile(profile, signal);
      async function checkIdentity() {
        const {fingerprint} = identity((await command('whoami')).stderr, profile);
        if (identities.get(disk) !== fingerprint) throw new SetupError('Profile changed. Choose again.');
      }
      await checkIdentity();
      const result = await command('disk', 'get', disk.id, '-o', 'json');
      const found = readDisk(json(result.stdout), profile.region);
      if (found.id !== disk.id || found.region !== disk.region || found.organization !== disk.organization || !found.available) {
        throw new SetupError('Disk changed or unavailable. Choose again.');
      }
      await checkIdentity();
      return found;
    },
  };
}
