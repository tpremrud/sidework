import {execFile} from 'node:child_process';
import {createHash, randomUUID} from 'node:crypto';
import {constants} from 'node:fs';
import {access, mkdir, readFile, realpath, rename, rm, stat, writeFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {delimiter, dirname, isAbsolute, join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {promisify} from 'node:util';

const exec = promisify(execFile);
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const bundledRex = '/Applications/Rex.app/Contents/Helpers/Rex Server.rex/Contents/MacOS/rex';

export function parseSessionLink(text) {
  if (typeof text !== 'string') return null;
  const value = text.trim();
  const link = /^codex:\/\/threads\/([^/\s]+)$/i.exec(value);
  const pair = link ? ['codex', link[1]] : value.split(/ +/);
  if (pair.length !== 2 || !['codex', 'claude'].includes(pair[0]) || !uuid.test(pair[1])) return null;
  return {provider: pair[0], sessionId: pair[1].toLowerCase()};
}

function projectFile(project) {
  if (typeof project !== 'string' || !project.trim() || project.length > 4096) {
    throw new Error('Supply the project identifier shown in Projects.');
  }
  const data = process.env.SIDEWORK_DATA_DIR || join(process.env.XDG_DATA_HOME || join(homedir(), '.local', 'share'), 'sidework');
  const name = createHash('sha256').update(project).digest('hex') + '.json';
  return join(data, 'session-links', name);
}

async function checkCwd(cwd) {
  if (typeof cwd !== 'string' || !isAbsolute(cwd)) throw new Error('Supply the absolute path to your project folder.');
  if (!(await stat(cwd)).isDirectory()) throw new Error('The linked project folder must be a directory.');
  return realpath(cwd);
}

export async function getProjectSession(project) {
  let data;
  try {
    data = await readFile(projectFile(project), 'utf8');
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
  const record = JSON.parse(data);
  const ref = parseSessionLink(record.link);
  if (record.project !== project || !ref || typeof record.cwd !== 'string' || !isAbsolute(record.cwd)) {
    throw new Error('Invalid local chat binding. Bind this project again.');
  }
  return {ref, cwd: record.cwd};
}

async function executable(name, fallback) {
  const paths = (process.env.PATH || '').split(delimiter).filter(isAbsolute).map(dir => join(dir, name));
  if (fallback) paths.push(fallback);
  for (const candidate of paths) {
    try {
      await access(candidate, constants.X_OK);
      if ((await stat(candidate)).isFile()) return candidate;
    } catch (error) {
      if (!['ENOENT', 'ENOTDIR', 'EACCES'].includes(error.code)) throw error;
    }
  }
  throw new Error(`${name} is unavailable. Install its CLI or add it to PATH, then reopen SideWork.`);
}

export async function openSessionLink(ref, {cwd}) {
  if (!ref || !['codex', 'claude'].includes(ref.provider) || typeof ref.sessionId !== 'string' || !uuid.test(ref.sessionId)) {
    throw new Error('Use a saved Codex or Claude session ID.');
  }
  const block = process.env.REX_BLOCK;
  if (!block) throw new Error('Open SideWork in Rex to resume a chat in a new pane.');
  const project = await checkCwd(cwd);
  const program = await executable(ref.provider);
  const rex = await executable('rex', process.platform === 'darwin' ? bundledRex : undefined);
  const action = ref.provider === 'codex' ? 'resume' : '--resume';
  await exec(rex, ['split', '-b', block, '-c', project, '--shell=none', '--label', `${ref.provider} chat`, '--', program, action, ref.sessionId], {timeout: 12000});
}

async function cli([action, project, flag, cwd, link, ...extra]) {
  if (action === 'unbind' && project && flag === undefined) {
    await rm(projectFile(project), {force: true});
    return;
  }
  if (action !== 'bind' || flag !== '--cwd' || extra.length || !parseSessionLink(link)) {
    throw new Error("Use bind PROJECT --cwd /absolute/project 'codex UUID' (or 'claude UUID'), or unbind PROJECT.");
  }
  const record = {project, cwd: await checkCwd(cwd), link};
  const dest = projectFile(project);
  await mkdir(dirname(dest), {recursive: true, mode: 0o700});
  const temp = join(dirname(dest), `.${randomUUID()}.tmp`);
  try {
    await writeFile(temp, JSON.stringify(record) + '\n', {flag: 'wx', mode: 0o600, flush: true});
    await rename(temp, dest);
  } finally {
    await rm(temp, {force: true});
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  cli(process.argv.slice(2)).catch(error => {
    process.stderr.write(error.message + '\n');
    process.exitCode = 1;
  });
}
