import {createHash, randomUUID} from 'node:crypto';
import {lstatSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {dataRoot} from './job-client.mjs';

function digest(text) {
  return createHash('sha256').update(text).digest('hex');
}

export function positionFor(url, reading) {
  const directory = join(dataRoot(), 'positions');
  const path = join(directory, digest(reading ? url : 'link\0' + url) + '.json');
  const version = digest(reading?.body?.join('\n\n') ?? url);
  function checkDirectory() {
    if (!lstatSync(directory).isDirectory()) throw new Error('Invalid positions directory');
  }
  return {
    load() {
      try {
        checkDirectory();
        const file = lstatSync(path);
        if (!file.isFile() || file.size > 1024) return null;
        const record = JSON.parse(readFileSync(path, 'utf8'));
        if (record.version === version && typeof record.block === 'string'
          && Number.isSafeInteger(record.offset) && record.offset >= 0) return record;
      } catch (error) {
        if (error.code !== 'ENOENT') return {warning: 'Could not load position.'};
      }
      return null;
    },
    save({block, offset}) {
      mkdirSync(directory, {recursive: true, mode: 0o700});
      checkDirectory();
      const temp = join(directory, '.' + randomUUID());
      try {
        writeFileSync(temp, JSON.stringify({version, block, offset}), {flag: 'wx', mode: 0o600});
        renameSync(temp, path);
      } finally {
        rmSync(temp, {force: true});
      }
    },
  };
}

// A screen row can move when text reflows or an image falls back to its description.
export function resumeLine(lines, position) {
  if (!position) return 0;
  return Math.max(0, lines.findLastIndex(line =>
    line.block === position.block && line.offset <= position.offset));
}
