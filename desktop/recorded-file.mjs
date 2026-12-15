import {createHash} from 'node:crypto';
import {closeSync, constants, fstatSync, openSync, readFileSync} from 'node:fs';

// These small, bundled files are data. Never execute or follow paths from an excerpt.
export function readPinned(file, hash) {
  const fd = openSync(file, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || stat.size > 65536) throw new Error('Invalid file');
    const bytes = readFileSync(fd);
    if (createHash('sha256').update(bytes).digest('hex') !== hash) throw new Error('Changed file');
    return bytes.toString('utf8');
  } finally {
    closeSync(fd);
  }
}
