// Offline SDK seam. Keep the resource record alive between launcher processes
// and serve a real loopback app that persists one piece of user-visible state.
import assert from 'node:assert/strict';
import {createHash, randomUUID} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {appendFile, readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';

const resource = join(process.env.TEST_CLOUD, 'resource.json');
const save = join(process.env.TEST_CLOUD, 'save.txt');
const log = action => appendFile(join(process.env.TEST_CLOUD, 'operations'), action + '\n');
const flag = name => readIfPresent(join(process.env.TEST_CLOUD, name));
let server;
if (await flag('watch-sdk')) await log('sdk');

async function readIfPresent(file) {
  try { return await readFile(file, 'utf8'); }
  catch (error) { if (error.code === 'ENOENT') return null; throw error; }
}

class Sandbox {
  constructor(record) {
    Object.assign(this, record);
    this.files = {uploadFile: async (bytes, path) => {
      assert.match(path, /^\/opt\/sidework\/[a-f0-9]{64}\/server.mjs$/);
      assert.equal(bytes.toString(), 'a prepared app');
    }};
  }

  async persist(status) {
    this.status = status;
    const {id, name, labels, mounts} = this;
    await writeFile(resource, JSON.stringify({id, name, labels, mounts, status}));
  }

  async refresh() { this.status = JSON.parse(await readFile(resource)).status; }
  async listPorts() { return []; }
  async start() {
    await log('start');
    if (await flag('block-start')) throw new Error('start failed');
    await this.persist('running');
  }
  async stop() {
    if (server) await new Promise(resolve => server.close(resolve));
    server = null;
    await log('stop');
    if (await flag('block-stop')) throw new Error('stop failed');
    if (await flag('write-on-stop')) await writeFile(save, '2');
    await this.persist('stopped');
  }

  async run(command, {env}) {
    await log('run');
    if (await flag('block-run')) throw new Error('command failed');
    if (await flag('rewrite-on-run')) await writeFile(save, '0');
    assert.equal(command, 'node server.mjs');
    assert.equal(env.SIDEWORK_SAVE_DIR, '/mnt/app-data');
    server = createServer(async (req, res) => {
      const previous = Number(await readIfPresent(save));
      const count = req.method === 'POST' ? previous + 1 : previous;
      if (req.method === 'POST') await writeFile(save, String(count));
      res.end(String(count));
    });
    await new Promise((resolve, reject) => server.once('error', reject).listen(0, '127.0.0.1', resolve));
  }

  async exec(command) {
    assert.ok(command.includes('/mnt/app-data/save.txt'));
    if (await flag('hold-read')) {
      await log('reading');
      while (await flag('hold-read')) await new Promise(resolve => setTimeout(resolve, 10));
    }
    return checksum();
  }
}

async function checksum() {
  const data = await readIfPresent(save);
  const stdout = data === null ? '' : createHash('sha256').update(data).digest('hex') + '  -';
  return {exitCode: 0, stdout};
}

export class Archil {
  disks = {get: async id => ({id, exec: async command => {
    if (command.includes('.sidework-writer')) {
      const prefix = '/mnt/archil/' + 'sidework/apps/';
      const local = command.replaceAll(/\/mnt\/archil\/sidework\/apps\/[0-9a-f]{24}/g, process.env.TEST_CLOUD);
      assert.ok(!local.includes(prefix));
      if (command.startsWith('mkdir') && await flag('partial-claim')) {
        execFileSync('/bin/sh', ['-c', local.split(' && ')[0]], {stdio: 'ignore'});
        if (await flag('lost-claim')) throw new Error('reply lost before token');
        return {exitCode: 1};
      }
      if (command.includes('rmdir') && await flag('partial-release')) {
        execFileSync('/bin/sh', ['-c', local.replace(/ && rmdir -- [^;]+/, '')], {stdio: 'ignore'});
        throw new Error('interrupted after removing token');
      }
      try {
        execFileSync('/bin/sh', ['-c', local], {stdio: 'ignore'});
      } catch { return {exitCode: 1}; }
      if (command.startsWith('mkdir') && await flag('hold-claim')) {
        await log('reserved');
        while (await flag('hold-claim')) await new Promise(resolve => setTimeout(resolve, 10));
      }
      if (command.includes('rmdir') && await flag('lost-release')) throw new Error('lost response');
      if (command.startsWith('mkdir') && await flag('lost-claim')) throw new Error('lost response');
      return {exitCode: 0};
    }
    if (command.includes('sha256sum')) {
      assert.match(command, /\/mnt\/archil\/sidework\/apps\/[a-f0-9]{24}\/save.txt/);
      assert.equal(JSON.parse(await readFile(resource)).status, 'stopped');
      if (await flag('fail-final-read')) throw new Error('Disk timeout');
      return checksum();
    }
    await log('mkdir');
    while (await flag('hold-mkdir')) await new Promise(resolve => setTimeout(resolve, 10));
    const exclusive = /mkdir -- /.test(command);
    return {exitCode: exclusive && await flag('occupied') ? 1 : 0};
  }})};
  sandboxes = {
    list: async ({name, labels}) => {
      const previous = await readIfPresent(resource);
      if (!previous) return [];
      const saved = JSON.parse(previous);
      if (await flag('barrier')) {
        await log('listed');
        while (await flag('barrier')) await new Promise(resolve => setTimeout(resolve, 10));
      }
      return (!name || saved.name === name) && saved.labels.sidework === labels.sidework ? [new Sandbox(saved)] : [];
    },
    create: async ({name, labels, mounts, memSizeMiB}) => {
      await log('create');
      if (await flag('lost-create')) throw new Error('unknown disposition');
      assert.match(mounts[0].subdirectory, /^sidework\/apps\/[a-f0-9]+$/);
      const sandbox = new Sandbox({id: await flag('repeated-id') || 'sbx-' + randomUUID(), name, labels, memSizeMiB,
        mounts: mounts.map(({disk, ...mount}) => ({...mount, diskId: disk.id, readOnly: false}))});
      assert.equal(memSizeMiB, 1024);
      await sandbox.persist(await flag('failed') ? 'failed' : 'running');
      return sandbox;
    },
  };
}

export async function forwardPort() {
  return {url: 'http://127.0.0.1:' + server.address().port, close: async () => {}};
}
