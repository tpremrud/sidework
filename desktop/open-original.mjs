import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {article} from './article.mjs';

const launch = promisify(execFile);

export async function openOriginal(value, {foreground = false} = {}) {
  const url = new URL(value);
  if (url.href !== article.url && !['https:', 'http:'].includes(url.protocol)) {
    throw new Error('Unsupported source address.');
  }
  if (process.platform === 'darwin') {
    // Reading links keep focus in Rex; interactive apps receive the keyboard.
    await launch('/usr/bin/open', foreground ? [url.href] : ['-g', url.href]);
    return;
  }
  await launch('xdg-open', [url.href]);
}
