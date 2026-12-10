// Offline SDK seam. Keep the resource record alive between launcher processes
// and serve a real loopback app that persists one piece of user-visible state.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createServer} from 'node:http';
import {readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';

const resource = join(process.env.TEST_CLOUD, 'resource.json');
const save = join(process.env.TEST_CLOUD, 'save.txt');
let server;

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
    await writeFile(resource, JSON.stringify({name: this.name, labels: this.labels, status}));
  }

  async refresh() { this.status = JSON.parse(await readFile(resource)).status; }
  async listPorts() { return []; }
  async start() { await this.persist('running'); }
  async stop() {
    if (server) await new Promise(resolve => server.close(resolve));
    server = null;
    await this.persist('stopped');
  }

  async run(command, {env}) {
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
    const data = await readIfPresent(save);
    const stdout = data === null ? '' : createHash('sha256').update(data).digest('hex') + ' save.txt';
    return {exitCode: 0, stdout};
  }
}

export class Archil {
  disks = {get: async () => ({exec: async () => ({exitCode: 0})})};
  sandboxes = {
    list: async ({name, labels}) => {
      const previous = await readIfPresent(resource);
      if (!previous) return [];
      const saved = JSON.parse(previous);
      return saved.name === name && saved.labels.sidework === labels.sidework ? [new Sandbox(saved)] : [];
    },
    create: async ({name, labels, mounts}) => {
      assert.match(mounts[0].subdirectory, /^sidework\/apps\/[a-f0-9]+$/);
      const sandbox = new Sandbox({name, labels});
      await sandbox.persist('running');
      return sandbox;
    },
  };
}

export async function forwardPort() {
  return {url: 'http://127.0.0.1:' + server.address().port, close: async () => {}};
}
