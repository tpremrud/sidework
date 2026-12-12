import {lstatSync, statSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

export const setupEntry = {
  id: 'archil-setup', kind: 'setup', headline: 'Set up Archil', action: 'Check local setup',
};

function keySource(env) {
  // The launcher gives ARCHIL_API_KEY precedence, including over the README's key file.
  if (env.ARCHIL_API_KEY) return env.ARCHIL_API_KEY.trim() ? 'Environment' : 'Empty env';
  if (!env.SIDEWORK_ARCHIL_KEY_FILE) return 'Missing';
  try {
    const file = lstatSync(env.SIDEWORK_ARCHIL_KEY_FILE);
    if (!file.isFile() || !(file.mode & 0o400)) return 'Check file';
    if (file.uid !== process.getuid() || file.mode & 0o077) return 'Not private';
    return file.size ? 'Private file' : 'Empty';
  } catch {
    return 'Check file';
  }
}

function runtimeInstalled(env) {
  const modules = env.SIDEWORK_ARCHIL_MODULES || env.SNAKE_ARCHIL_MODULES ||
    fileURLToPath(new URL('../apps/node_modules', import.meta.url));
  try {
    return ['index.mjs', 'tunnel.mjs'].every(name => statSync(join(modules, 'disk/dist', name)).isFile());
  } catch {
    return false;
  }
}

// Return only display-safe states. No key file reads, SDK execution, login, or requests.
export function localSetup(env = process.env) {
  const key = keySource(env);
  const runtime = runtimeInstalled(env);
  const region = Boolean(env.ARCHIL_REGION?.trim());
  const disk = Boolean(env.ARCHIL_DISK_ID?.trim());
  const override = !runtime && Boolean(env.SIDEWORK_ARCHIL_MODULES || env.SNAKE_ARCHIL_MODULES);
  return {runtime, key, region, disk, override,
    complete: runtime && region && disk && ['Environment', 'Private file'].includes(key)};
}

export function setupDetail(add, setup) {
  add('Set up Archil', 'title');
  add('Local · Account unchecked');
  add('');
  const setting = (label, status) => add(label.padEnd(16) + status);
  setting('App runtime', setup.runtime ? 'Found' : 'Missing');
  setting('Key source', setup.key);
  setting('Region', setup.region ? 'Set' : 'Missing');
  setting('Disk ID', setup.disk ? 'Set' : 'Missing');
  add('');
  if (setup.complete) {
    add('Local settings found', 'label');
    add('Press Esc, then a to add an app. Opening it uses credits.');
  } else {
    add('Next step', 'label');
    if (setup.key === 'Empty env') {
      add('Unset ARCHIL_API_KEY in your shell and restart. It overrides the key file.');
    } else if (['Not private', 'Check file', 'Empty'].includes(setup.key)) {
      add('Use a private, nonempty key file as shown in the README.');
    } else if (setup.override) {
      add('Clear the app runtime override and restart using the README launch command.');
    } else if (!setup.runtime) {
      add('From the repository root run');
      add('npm ci --prefix apps');
    } else {
      add('Follow the account steps in the README, then restart from that shell.');
    }
  }
  add('');
  add('README → Play and resume Snake');
  add('');
  add('This checks local file metadata and settings only. The app uses a regional key, a Disk ID and a matching region. Never paste credentials into Projects.');
  add('To change environment settings, restart SideWork from the configured shell.');
}
