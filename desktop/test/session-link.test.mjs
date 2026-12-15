import test from 'node:test';
import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {chmod, mkdir, mkdtemp, readFile, readdir, realpath, rm, stat, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {promisify} from 'node:util';
import {parseSessionLink} from '../session-link.mjs';

const run = promisify(execFile);
const moduleURL = new URL('../session-link.mjs', import.meta.url);
const cli = fileURLToPath(moduleURL);
const id = '12345678-1234-4123-8123-123456789abc';

test('only explicit provider session IDs or Codex thread links are accepted', () => {
  for (const text of [`codex://threads/${id}`, `codex ${id}`]) {
    assert.deepEqual(parseSessionLink(text), {provider: 'codex', sessionId: id});
  }
  assert.deepEqual(parseSessionLink(`claude ${id}`), {provider: 'claude', sessionId: id});
  for (const value of [null, id, 'codex --last', 'claude --continue', `claude ${id};pwd`, `codex://threads/${id}?x=1`, `https://example.org/${id}`]) {
    assert.equal(parseSessionLink(value), null);
  }
});

test('a local binding survives restart and Rex receives literal arguments in the bound folder', async t => {
  const base = await mkdtemp(join(tmpdir(), 'sidework-session-'));
  t.after(() => rm(base, {recursive: true, force: true}));
  const project = 'snake; echo this-is-a-project-id';
  const cwd = join(base, 'workspace with spaces');
  const bin = join(base, 'bin');
  await mkdir(cwd);
  await mkdir(bin);
  const env = {...process.env, SIDEWORK_DATA_DIR: join(base, 'private'), PATH: bin,
    REX_BLOCK: 'test-anchor', ARGV_PATH: join(base, 'args.json')};
  for (const name of ['rex', 'codex', 'claude']) {
    const program = join(bin, name);
    await writeFile(program, `#!${process.execPath}\nrequire("node:fs").writeFileSync(process.env.ARGV_PATH, JSON.stringify(process.argv.slice(2)));\n`);
    await chmod(program, 0o700);
  }
  const read = `import {getProjectSession} from ${JSON.stringify(moduleURL.href)}; console.log(JSON.stringify(await getProjectSession(process.argv[1])))`;
  const open = `import {getProjectSession,openSessionLink} from ${JSON.stringify(moduleURL.href)}; const binding=await getProjectSession(process.argv[1]); await openSessionLink(binding.ref,{cwd:binding.cwd})`;
  for (const [provider, action] of [['codex', 'resume'], ['claude', '--resume']]) {
    await run(process.execPath, [cli, 'bind', project, '--cwd', cwd, `${provider} ${id}`], {env});
    const binding = JSON.parse((await run(process.execPath, ['--input-type=module', '-e', read, project], {env})).stdout);
    assert.deepEqual(binding.ref, {provider, sessionId: id});
    await run(process.execPath, ['--input-type=module', '-e', open, project], {env});
    assert.deepEqual(JSON.parse(await readFile(env.ARGV_PATH, 'utf8')), [
      'split', '-b', 'test-anchor', '-c', binding.cwd, '--shell=none', '--label', `${provider} chat`, '--', join(bin, provider), action, id,
    ]);
  }
  const dir = join(env.SIDEWORK_DATA_DIR, 'session-links');
  const [record] = await readdir(dir);
  assert.equal((await stat(join(dir, record))).mode & 0o777, 0o600);
  await rm(join(bin, 'claude'));
  await assert.rejects(run(process.execPath, ['--input-type=module', '-e', open, project], {env}), /claude is unavailable/);
  await assert.rejects(run(process.execPath, ['--input-type=module', '-e', open, project], {env: {...env, REX_BLOCK: ''}}), /Open SideWork in Rex/);
  await rm(cwd, {recursive: true});
  await assert.rejects(run(process.execPath, ['--input-type=module', '-e', open, project], {env}), error => {
    assert.match(error.stderr, /The linked project folder is unavailable/);
    assert.ok(!error.stderr.includes(cwd));
    return true;
  });
  await run(process.execPath, [cli, 'unbind', project], {env});
  assert.equal((await run(process.execPath, ['--input-type=module', '-e', read, project], {env})).stdout.trim(), 'null');
});

test('local chat discovery asks for the folder and discards other results', async t => {
  const base = await mkdtemp(join(tmpdir(), 'sidework-chat-list-'));
  t.after(() => rm(base, {recursive: true, force: true}));
  const bin = join(base, 'bin');
  await mkdir(bin);
  const program = join(bin, 'codex');
  const mock = `#!${process.execPath}
const lines = require('node:readline').createInterface({input:process.stdin});
lines.on('line', line => {
  const request = JSON.parse(line);
  if (request.method === 'initialize') {
    console.log('null');
    console.log(JSON.stringify({id:request.id,result:{}}));
  }
  if (request.method === 'thread/list') {
    require('node:assert/strict').equal(request.params.cwd, process.cwd());
    const id = ${JSON.stringify(id)};
    const data = [null,
      {id:[id],cwd:process.cwd(),name:'PRIVATE_ID'},
      {id,cwd:process.cwd(),name:{private:'PRIVATE_CHAT'}},
      {id,cwd:process.cwd(),name:'PRIVATE_CHAT\\u001b'},
      {id,cwd:process.cwd(),name:'Snake design'},
      {id,cwd:'/other/workspace',name:'Other project'}];
    console.log(JSON.stringify({id:request.id,result:{data}}));
  }
});
`;
  await writeFile(program, mock, {mode: 0o700});
  const script = `import {listProjectChats} from ${JSON.stringify(moduleURL.href)};
    console.log(JSON.stringify(await listProjectChats(process.argv[1])));`;
  const {stdout} = await run(process.execPath, ['--input-type=module', '-e', script, base],
    {env:{...process.env,PATH:bin}});
  assert.deepEqual(JSON.parse(stdout), [{id,label:'Snake design'}]);
});

test('a prepared app can bind or clear a chat by folder in a fresh library', async t => {
  const base = await mkdtemp(join(tmpdir(), 'sidework-app-chat-'));
  t.after(() => rm(base, {recursive: true, force: true}));
  const cwd = join(base, 'project with spaces');
  await mkdir(cwd);
  await writeFile(join(cwd, 'sidework-app.json'), JSON.stringify({
    name: 'Test app', image: 'node:24', command: 'node server.mjs', port: 3000, files: ['server.mjs'],
  }));
  await writeFile(join(cwd, 'server.mjs'), '// fixture');
  const env = {...process.env, SIDEWORK_DATA_DIR: join(base, 'library')};
  const registryURL = new URL('../../apps/registry.mjs', import.meta.url);
  const register = `import {registerApp} from ${JSON.stringify(registryURL.href)};
    const app = await registerApp(process.argv[1]);
    console.log('app-' + app.id);`;
  const {stdout} = await run(process.execPath, ['--input-type=module', '-e', register, cwd], {env});
  const project = stdout.trim();
  const read = `import {getProjectSession} from ${JSON.stringify(moduleURL.href)};
    console.log(JSON.stringify(await getProjectSession(process.argv[1])));`;
  for (const [provider, link] of [['codex', `codex://threads/${id}`], ['claude', `claude ${id}`]]) {
    await run(process.execPath, [cli, 'bind-app', cwd, link], {env});
    const {stdout: result} = await run(process.execPath, ['--input-type=module', '-e', read, project], {env});
    const binding = JSON.parse(result);
    assert.deepEqual(binding.ref, {provider, sessionId: id});
    assert.equal(binding.cwd, await realpath(cwd));
  }
  await run(process.execPath, [cli, 'unbind-app', cwd], {env});
  const {stdout: cleared} = await run(process.execPath, ['--input-type=module', '-e', read, project], {env});
  assert.equal(cleared.trim(), 'null');
});

test('bad local bindings never echo their contents and can be replaced', async t => {
  const base = await mkdtemp(join(tmpdir(), 'sidework-invalid-'));
  t.after(() => rm(base, {recursive:true, force:true}));
  const env = {...process.env, SIDEWORK_DATA_DIR:base};
  const read = `import {getProjectSession} from ${JSON.stringify(moduleURL.href)};
    try { await getProjectSession('Garden'); } catch (error) { console.log(error.message); }`;
  const bind = () => run(process.execPath, [cli, 'bind', 'Garden', '--cwd', base, 'codex '+id], {env});
  await bind();
  const dir = join(base, 'session-links');
  const path = join(dir, (await readdir(dir))[0]);
  const valid = JSON.parse(await readFile(path, 'utf8'));
  for (const broken of ['PRIVATE_CHAT malformed', 'null', JSON.stringify({...valid, label:{private:'PRIVATE_CHAT'}}),
    JSON.stringify({...valid, label:'PRIVATE_CHAT\u001b'}), JSON.stringify({...valid, link:'PRIVATE_CHAT'}),
    JSON.stringify({...valid, project:'Wrong'})]) {
    await writeFile(path, broken);
    const result = await run(process.execPath, ['--input-type=module','-e',read], {env});
    assert.equal(result.stdout.trim(), 'Chat link invalid. Relink this project.');
    assert.equal(result.stderr, '');
  }
  await bind();
  assert.equal((await run(process.execPath, ['--input-type=module','-e',read], {env})).stdout, '');
});
