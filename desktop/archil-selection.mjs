import {randomUUID} from 'node:crypto';
import {closeSync, constants, fstatSync, mkdirSync, openSync, readFileSync, renameSync, rmSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {isDiskId, regions} from './archil-cli.mjs';
import {dataRoot} from './job-client.mjs';

const filename = 'archil-selection.json';

export function lastDisk(root = dataRoot()) {
  let fd;
  try {
    fd = openSync(join(root, filename), constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
    const info = fstatSync(fd);
    if (!info.isFile() || info.uid !== process.getuid() || info.mode & 0o077 || info.size > 1024) return null;
    const {id, region} = JSON.parse(readFileSync(fd, 'utf8'));
    return isDiskId(id) && regions.includes(region) ? {id, region} : null;
  } catch {
    return null;
  } finally {
    if (fd !== undefined) closeSync(fd);
  }
}

export function rememberDisk({id, region}, root = dataRoot()) {
  mkdirSync(root, {recursive:true, mode:0o700});
  const pending = join(root, filename + '.' + randomUUID());
  try {
    writeFileSync(pending, JSON.stringify({id, region}) + '\n', {flag:'wx', mode:0o600, flush:true});
    renameSync(pending, join(root, filename));
  } finally {
    rmSync(pending, {force:true});
  }
}
