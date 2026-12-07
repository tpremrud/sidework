import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
import {article} from './article.mjs';

const launch = promisify(execFile);

export async function openOriginal(value) {
  const url = new URL(value);
  if (url.href !== article.url && !['https:', 'http:'].includes(url.protocol)) {
    throw new Error('Unsupported source address.');
  }
  if (process.platform === 'darwin') {
    // Keep the keyboard in Rex while opening the requested source.
    await launch('/usr/bin/open', ['-g', url.href]);
    return;
  }
  await launch('xdg-open', [url.href]);
}
