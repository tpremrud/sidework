import assert from 'node:assert/strict';
import {fork} from 'node:child_process';
import {once} from 'node:events';
import {mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';

// Pause the actual server after flushing the temporary file on either side of publication.
const instrument = `
  import {Server} from 'node:http';
  import {promises} from 'node:fs';
  import {syncBuiltinESMExports} from 'node:module';
  const listen = Server.prototype.listen;
  Server.prototype.listen = function (...args) {
    this.once('listening', () => process.send({port:this.address().port}));
    return listen.apply(this, args);
  };
  if (process.env.INTERRUPT) {
    const rename = promises.rename;
    promises.rename = async (file, destination) => {
      if (process.env.INTERRUPT === 'after') await rename(file, destination);
      process.send({file, destination});
      await new Promise(() => {});
    };
    syncBuiltinESMExports();
  }
`;

async function start(t, path, interrupt = '') {
  const child = fork(new URL('./server.mjs', import.meta.url), [], {
    env: {SNAKE_SAVE: path, PORT: '0', INTERRUPT: interrupt},
    execArgv: ['--import', 'data:text/javascript,' + encodeURIComponent(instrument)],
    silent: true,
  });
  const exited = once(child, 'exit');
  async function kill() {
    child.kill('SIGKILL');
    await exited;
  }
  t.after(kill);
  const [{port}] = await once(child, 'message');
  const url = 'http://127.0.0.1:' + port + '/game';
  const move = () => fetch(url, {method: 'POST', headers: {'content-type': 'application/json'},
    body: JSON.stringify({action: 'move', direction: 'right', revision: 3})});
  return {child, kill, move, read: async () => (await fetch(url)).json()};
}

async function compare(t, phase) {
  const dir = await mkdtemp(join(tmpdir(), 'interrupted-game-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  const saved = {body: [148, 166, 165, 164], direction: 'up', food: 47, score: 1, moves: 2, phase: 'playing', revision: 3};
  const next = {body: [149, 148, 166, 165], direction: 'right', food: 47, score: 1, moves: 3, phase: 'playing', revision: 4};
  const healthy = join(dir, 'healthy.json');
  const interrupted = join(dir, 'interrupted.json');
  for (const file of [healthy, interrupted]) await writeFile(file, JSON.stringify(saved));
  const control = await start(t, healthy);
  assert.deepEqual(await (await control.move()).json(), next);

  const app = await start(t, interrupted, phase);
  const paused = once(app.child, 'message');
  const pending = app.move().catch(() => null);
  const [{file, destination}] = await paused;
  assert.equal(destination, interrupted);
  const published = phase === 'after';
  assert.deepEqual(JSON.parse(await readFile(published ? destination : file)), next);
  await app.kill();
  assert.equal(await pending, null);
  const durable = published ? next : saved;
  assert.equal(await readFile(interrupted, 'utf8'), JSON.stringify(durable));

  const retry = await start(t, interrupted);
  assert.deepEqual(await retry.read(), durable);
  const result = await retry.move();
  assert.equal(result.status, published ? 409 : 200);
  assert.deepEqual(await result.json(), next);
  const duplicate = await retry.move();
  assert.equal(duplicate.status, 409);
  assert.deepEqual(await duplicate.json(), next);
  assert.deepEqual(await readFile(interrupted), await readFile(healthy));
}

test('a kill before rename keeps the prior board and replay commits exactly one move',
  {timeout: 15_000}, t => compare(t, 'before'));

test('a kill after rename but before the reply retains the move and rejects its replay',
  {timeout: 15_000}, t => compare(t, 'after'));
