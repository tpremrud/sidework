import test from 'node:test';
import assert from 'node:assert/strict';
import {chmodSync, copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {checkRunners, keySource, privateDisks, summarizeRunners} from '../archil-runners.mjs';

const id = 'dsk-1234abcdef';
const region = 'aws-us-east-1';

test('never substitute the app Disk for the job Disk or probe a different destination', async () => {
  const env = {ARCHIL_DISK_ID: id, SIDEWORK_ARCHIL_DISK_ID: 'dsk-abcd', ARCHIL_REGION: region};
  const [app, job] = privateDisks(env);
  assert.deepEqual([app.id, job.id], [id, 'dsk-abcd']);
  assert.deepEqual(await checkRunners(app, undefined, env), {app:'Key missing', job:'Different Disk'});
  assert.deepEqual(await checkRunners({...job, region:'aws-us-west-2'}, undefined, env),
    {app:'Wrong region', job:'Wrong region'});
  assert.deepEqual(privateDisks({...env, SIDEWORK_ARCHIL_DISK_ID:id}), [app]);
  assert.deepEqual(privateDisks({...env, ARCHIL_REGION:'invalid'}), []);
});

test('read only the selected key files and discard private diagnostics', async t => {
  const home = mkdtempSync(join(tmpdir(), 'runner-'));
  t.after(() => rmSync(home, {recursive:true, force:true}));
  const job = join(home, '.config/sidework');
  mkdirSync(job, {recursive:true});
  const env = {HOME: home, PATH:process.env.PATH, ARCHIL_DISK_ID:id, SIDEWORK_ARCHIL_DISK_ID:id,
    ARCHIL_REGION:region, SIDEWORK_ARCHIL_KEY_FILE:join(home,'app-key'), SIDEWORK_PYTHON:join(home,'check')};
  writeFileSync(env.SIDEWORK_ARCHIL_KEY_FILE,'NEVER-SHOW', {mode:0o600});
  // A restrictive umask can remove the read bits this test needs at creation.
  chmodSync(env.SIDEWORK_ARCHIL_KEY_FILE, 0o644);
  assert.equal(keySource(env), 'Not private');
  writeFileSync(join(job, 'archil-api-key'),'NEVER-SHOW', {mode:0o600});
  writeFileSync(env.SIDEWORK_PYTHON, '#!/bin/sh\necho "$SIDEWORK_ARCHIL_DISK_ID" > "$HOME/seen"\necho NEVER-SHOW >&2\necho Visible\n', {mode:0o700});
  const target = {id,region};
  assert.deepEqual(await checkRunners(target, undefined, env), {app:'Not private', job:'Visible'});
  assert.equal(readFileSync(join(home,'seen'),'utf8').trim(), id);
  chmodSync(env.SIDEWORK_ARCHIL_KEY_FILE, 0o600);
  env.SIDEWORK_ARCHIL_MODULES = home;
  writeFileSync(env.SIDEWORK_PYTHON, '#!/bin/sh\necho NEVER-SHOW\n');
  assert.deepEqual(await checkRunners(target, undefined, env), {app:'Runtime override', job:'Check failed'});
});

test('each real controller probe uses its own file and passes only matching metadata', async t => {
  const home = mkdtempSync(join(tmpdir(), 'runner copy-'));
  t.after(() => rmSync(home, {recursive:true, force:true}));
  const desktop = join(home,'desktop');
  const sdk = join(home,'apps/node_modules/disk/dist');
  const jobDir = join(home,'.config/sidework');
  for (const folder of [desktop, sdk, jobDir]) mkdirSync(folder, {recursive:true});
  for (const file of ['archil-runners.mjs','archil-cli.mjs','archil-job-check.py']) {
    copyFileSync(new URL('../' + file, import.meta.url), join(desktop,file));
  }
  const {checkRunners: check} = await import(pathToFileURL(join(desktop,'archil-runners.mjs')));
  const tunnel = join(sdk,'tunnel.mjs');
  writeFileSync(tunnel, 'export function forwardPort() {}');
  writeFileSync(join(sdk,'index.mjs'), [
    'export class Archil { constructor({apiKey,region}) {',
    '  if (apiKey !== "app-test" || process.env.SIDEWORK_ARCHIL_DISK_ID) throw new Error("wrong key");',
    '  this.disks = {get: id => ({id,organization:"demo",region,provider:"aws",status:"available"})};',
    '} }',
  ].join('\n'));
  const archil = join(home, 'archil.py');
  const client = [
    'import os, types',
    'class Archil:',
    '    def __init__(self, api_key, region, **opts):',
    '        assert api_key == "job-test" and "ARCHIL_DISK_ID" not in os.environ',
    '        self.disks = self',
    '        self.region = region',
    '    def __enter__(self): return self',
    '    def __exit__(self, *args): pass',
    '    def get(self, disk):',
    '        return types.SimpleNamespace(id=disk, provider="aws", region=self.region, status="available")',
  ].join('\n');
  const mount = '\nclass ExecMountSpec:\n    def __init__(self, disk, read_only):\n        assert read_only\n        self.disk = disk\n';
  writeFileSync(archil, client + mount);
  const env = {HOME: home, PATH:process.env.PATH, ARCHIL_DISK_ID:id, SIDEWORK_ARCHIL_DISK_ID:id,
    ARCHIL_REGION:region, SIDEWORK_ARCHIL_KEY_FILE:join(home,'app-key'), SIDEWORK_PYTHON:join(home,'python')};
  writeFileSync(env.SIDEWORK_PYTHON, '#!/bin/sh\nexec python3 -IB -c \'import runpy,sys,os; sys.path.insert(0,os.environ["HOME"]); runpy.run_path(sys.argv[1],run_name="__main__")\' "$2"\n', {mode:0o700});
  writeFileSync(env.SIDEWORK_ARCHIL_KEY_FILE,'app-test\n',{mode:0o600});
  writeFileSync(join(jobDir,'archil-api-key'),'job-test\n',{mode:0o600});
  assert.deepEqual(await check({id,region},undefined,env), {app:'Visible',job:'Visible'});
  writeFileSync(archil, client);
  assert.deepEqual(await check({id,region},undefined,env), {app:'Visible',job:'Missing SDK'});
  writeFileSync(archil, client + mount);
  writeFileSync(tunnel, '');
  assert.deepEqual(await check({id,region},undefined,env), {app:'Missing SDK',job:'Visible'});
  writeFileSync(tunnel, 'export function forwardPort() {}');
  writeFileSync(env.SIDEWORK_ARCHIL_KEY_FILE,'job-test');
  assert.deepEqual(await check({id,region},undefined,env), {app:'Check failed',job:'Visible'});
  writeFileSync(env.SIDEWORK_ARCHIL_KEY_FILE,'app-test');
  writeFileSync(archil, client.replace('return types.SimpleNamespace', 'raise TimeoutError("NEVER-SHOW")\n        return types.SimpleNamespace') + mount);
  writeFileSync(join(sdk,'index.mjs'), 'export class Archil { disks = {get: () => {throw Object.assign(new Error("NEVER-SHOW"),{name:"TimeoutError",code:"ETIMEDOUT"})}} }');
  assert.deepEqual(await check({id,region},undefined,env), {app:'Timed out',job:'Timed out'});
  for (const variable of ['PYTHONHOME', 'PYTHONPATH']) {
    assert.deepEqual(await check({id,region},undefined,{...env,[variable]:home}), {app:'Timed out',job:'Runtime override'});
  }
  for (const [value, app] of [['invalid','Runtime override'], ['0','Timed out']]) {
    assert.deepEqual(await check({id,region},undefined,{...env,ARCHIL_MAX_THROTTLE_WAIT:value}), {app,job:'Timed out'});
  }
  const stop = AbortSignal.abort();
  await assert.rejects(check({id,region},stop,env), {name:'AbortError'});
});

test('coverage counts definitive denials but only a successful read establishes visibility', () => {
  for (const [app, job, checked, visible, preserve] of [
    ['Visible','Visible',2,2,false],
    ['Set region','Missing SDK',0,0,false],
    ['Visible','Different Disk',1,1,false],
    ['Timed out','Check failed',0,0,true],
    ['Access denied','Set Disk ID',1,0,true],
    ['Access denied','Visible',2,1,true],
    ['Wrong Disk','Unavailable',2,0,true],
  ]) {
    assert.deepEqual(summarizeRunners({app,job}), {checked,visible,preserve});
  }
});
