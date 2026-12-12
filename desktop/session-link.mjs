import {execFile, spawn} from 'node:child_process';
import {createHash, randomUUID} from 'node:crypto';
import {constants} from 'node:fs';
import {access, mkdir, readFile, realpath, rename, rm, stat, writeFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {delimiter, dirname, isAbsolute, join} from 'node:path';
import {createInterface} from 'node:readline';
import {pathToFileURL} from 'node:url';
import {promisify} from 'node:util';
import {getApp} from '../apps/registry.mjs';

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
  try {
    if ((await stat(cwd)).isDirectory()) return await realpath(cwd);
  } catch {
    // Filesystem errors include paths that do not belong in the notice.
  }
  throw new Error('The linked project folder is unavailable.');
}

function validLabel(label) {
  return label == null || (typeof label === 'string' && !/\p{Cc}/u.test(label));
}

export async function getProjectSession(project, projectRoot) {
  const invalid = new Error('Chat link invalid. Relink this project.');
  let record;
  try {
    record = JSON.parse(await readFile(projectFile(project), 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw invalid;
  }
  const ref = parseSessionLink(record?.link);
  if (!ref || record.project !== project || typeof record.cwd !== 'string' || !isAbsolute(record.cwd) ||
      /\p{Cc}/u.test(record.cwd) || !validLabel(record.label)) {
    throw invalid;
  }
  const cwd = await checkCwd(record.cwd);
  if (projectRoot != null && cwd !== await checkCwd(projectRoot)) throw invalid;
  return {ref, cwd, ...(record.label ? {label: record.label} : {})};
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
  try {
    await exec(rex, ['split', '-b', block, '-c', project, '--shell=none', '--label', `${ref.provider} chat`, '--', program, action, ref.sessionId], {timeout: 12000});
  } catch {
    throw new Error('Could not open the linked chat in Rex.');
  }
}

export async function listProjectChats(cwd) {
  const folder = await checkCwd(cwd);
  const codex = await executable('codex');
  const threads = await new Promise((resolve, reject) => {
    const child = spawn(codex, ['app-server', '--listen', 'stdio://'], {
      cwd: folder,
      stdio: ['pipe', 'pipe', 'ignore'],
    });
    const lines = createInterface({input: child.stdout});
    let finished = false;
    function finish(error, data) {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      lines.close();
      child.stdin.end();
      child.kill();
      if (error) reject(error);
      else resolve(data);
    }
    const unavailable = () => finish(new Error('Could not list local Codex chats.'));
    const timer = setTimeout(unavailable, 8000);
    const send = request => child.stdin.write(JSON.stringify(request)+'\n');
    child.once('error', unavailable);
    child.once('exit', unavailable);
    child.stdin.on('error', unavailable);
    lines.on('line', line => {
      let reply;
      try {
        reply = JSON.parse(line);
      } catch {
        return;
      }
      if (!reply || finished) return;
      if (reply.id === 1 && reply.result) {
        send({method:'initialized'});
        send({id:2, method:'thread/list', params:{cwd:folder, limit:30, sortKey:'updated_at', useStateDbOnly:true}});
      } else if (reply.id === 2 && Array.isArray(reply.result?.data)) {
        finish(null, reply.result.data);
      } else if (reply.error && (reply.id === 1 || reply.id === 2)) {
        unavailable();
      }
    });
    send({id:1, method:'initialize', params:{clientInfo:{name:'sidework',version:'0.1.0'}}});
  });
  return threads.filter(thread => thread?.cwd === folder && typeof thread.id === 'string' &&
    uuid.test(thread.id) && validLabel(thread.name))
    .map(thread => {
      const updated = Number.isFinite(thread.updatedAt) ? new Date(thread.updatedAt * 1000).toLocaleString() : '';
      return {id:thread.id, label:thread.name?.trim() || ['Untitled chat',updated].filter(Boolean).join(' · ')};
    });
}

export async function bindProjectSession(project, cwd, link, label) {
  const ref = parseSessionLink(link);
  if (!ref || !validLabel(label)) throw new Error('Choose an existing chat.');
  const record = {project, cwd: await checkCwd(cwd), link, ...(label ? {label} : {})};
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

async function cli([action, project, flag, cwd, link, ...extra]) {
  if (['bind-app', 'unbind-app'].includes(action)) {
    const binding = action === 'bind-app';
    if (!project || cwd !== undefined || (binding ? !parseSessionLink(flag) : flag !== undefined)) {
      throw new Error("Use bind-app /absolute/app 'codex UUID' (or 'claude UUID'), or unbind-app /absolute/app.");
    }
    const app = await getApp(await checkCwd(project));
    const appProject = 'app-' + app.id;
    if (binding) await bindProjectSession(appProject, app.root, flag);
    else await rm(projectFile(appProject), {force: true});
    return;
  }
  if (action === 'unbind' && project && flag === undefined) {
    await rm(projectFile(project), {force: true});
    return;
  }
  if (action !== 'bind' || flag !== '--cwd' || extra.length || !parseSessionLink(link)) {
    throw new Error("Use bind PROJECT --cwd /absolute/project 'codex UUID' (or 'claude UUID'), or unbind PROJECT.");
  }
  await bindProjectSession(project, cwd, link);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  cli(process.argv.slice(2)).catch(error => {
    process.stderr.write(error.message + '\n');
    process.exitCode = 1;
  });
}
