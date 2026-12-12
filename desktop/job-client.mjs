import {execFile, spawn} from 'node:child_process';
import {existsSync} from 'node:fs';
import {homedir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

export const root = fileURLToPath(new URL('..', import.meta.url));
export function dataRoot() {
  return process.env.SIDEWORK_DATA_DIR || join(process.env.XDG_DATA_HOME || join(homedir(), '.local', 'share'), 'sidework');
}
export function pythonJob(file, args = [], input = '', signal) {
  return new Promise((resolve, reject) => {
    const child = execFile(process.env.SIDEWORK_PYTHON || 'python3', ['-B',join(root,file),...args],
      {timeout:150_000, maxBuffer:8*1024*1024}, (error, stdout, stderr) => {
        let result;
        try { result = JSON.parse(stdout); } catch { /* A process error may have only stderr. */ }
        if (error || result === undefined) {
          const message = result?.error || stderr.trim().split('\n').at(-1) || 'The worker could not return a result.';
          reject(new Error(message.slice(0,300)));
        } else resolve(result);
      });
    if (signal) {
      // Stop this read-only process even if it ignores the default termination signal.
      const stop = () => child.kill('SIGKILL');
      if (signal.aborted) stop();
      else signal.addEventListener('abort', stop, {once: true});
      child.once('close', () => signal.removeEventListener('abort', stop));
    }
    child.stdin.on('error', () => {});
    child.stdin.end(input);
  });
}

export const feed = (args, input) => pythonJob('s3jobs/feed.py', args, input);
export function wakeCollector(topic) {
  const proc=spawn(process.env.SIDEWORK_PYTHON || 'python3',
    ['-B',join(root,'s3jobs/feed.py'),'tick','--topic',topic],{detached:true,stdio:'ignore'});
  proc.on('error', () => {});
  proc.unref();
}
export const hasRuntime = () => existsSync(join(root,'runtime/sidework.py'));
export const runtime = (args) => pythonJob('runtime/sidework.py', args);
// Preserve emoji sequences such as 👩‍💻 while keeping other format and terminal controls out.
const controls = /(?<=\p{Extended_Pictographic}[\uFE0F\p{Emoji_Modifier}]?)(\u200d)(?=\p{Extended_Pictographic})|[\p{Cc}\p{Cf}]/gu;
export function visibleText(value) {
  if (typeof value === 'object') return '';
  return String(value ?? '').replace(controls, (_, joiner) => joiner ?? ' ').trim();
}
