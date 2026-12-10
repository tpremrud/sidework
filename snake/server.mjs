import { createServer } from 'node:http';
import { randomInt, randomUUID } from 'node:crypto';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';

const size = 18;
const defaultSave = process.env.SIDEWORK_SAVE_DIR ? resolve(process.env.SIDEWORK_SAVE_DIR, 'game.json') : './snake-save.json';
const destination = resolve(process.env.SNAKE_SAVE || defaultSave);
const html = await readFile(new URL('./index.html', import.meta.url));
const vectors = { up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0] };
const fresh = () => ({
  body: [165, 164, 163], direction: 'right', food: 166, score: 0, moves: 0,
  phase: 'playing', revision: 0,
});

let game = fresh();
try {
  const saved = JSON.parse(await readFile(destination, 'utf8'));
  if (!Array.isArray(saved.body) || !saved.body.length || !Object.hasOwn(vectors, saved.direction) ||
      !Number.isInteger(saved.revision) || !Number.isInteger(saved.moves) ||
      !['playing', 'lost', 'won'].includes(saved.phase)) {
    throw new Error('Invalid Snake save');
  }
  game = saved;
} catch (error) {
  if (error.code !== 'ENOENT') throw error;
}

function step(game, direction) {
  if (game.phase !== 'playing') return game;
  const [oldX, oldY] = vectors[game.direction];
  const [newX, newY] = vectors[direction];
  if (newX === -oldX && newY === -oldY) direction = game.direction;
  const [dx, dy] = vectors[direction];
  const x = game.body[0] % size + dx;
  const y = Math.floor(game.body[0] / size) + dy;
  const next = y * size + x;
  const ate = game.food === next;
  const retained = ate ? game.body : game.body.slice(0, -1);
  const changed = { ...game, direction, moves: game.moves + 1 };
  if (x < 0 || y < 0 || x >= size || y >= size || retained.includes(next)) {
    return { ...changed, phase: 'lost' };
  }
  const body = [next, ...retained];
  if (!ate) return { ...changed, body };
  const free = Array.from({ length: size * size }, (_, i) => i).filter(i => !body.includes(i));
  return { ...changed, body, score: game.score + 1, food: free.length ? free[randomInt(free.length)] : null,
    phase: free.length ? 'playing' : 'won' };
}

let pending = Promise.resolve();
function save(action, direction, revision) {
  const result = pending.then(async () => {
    if (revision !== game.revision) return { conflict: true, game };
    const next = action === 'new' ? fresh() : action === 'move' ? step(game, direction) : game;
    const saved = { ...next, revision: game.revision + 1 };
    await mkdir(dirname(destination), { recursive: true });
    const temporary = destination + '.' + randomUUID();
    await writeFile(temporary, JSON.stringify(saved), { flush: true, mode: 0o600 });
    await rename(temporary, destination);
    game = saved;
    return { game };
  });
  pending = result.catch(() => {});
  return result;
}

const server = createServer(async (request, response) => {
  const send = (status, data, contentType = 'application/json') => {
    response.writeHead(status, { 'Content-Type': contentType, 'Cache-Control': 'no-store' });
    response.end(contentType === 'application/json' ? JSON.stringify(data) : data);
  };
  try {
    if (request.method === 'GET' && request.url === '/') return send(200, html, 'text/html; charset=utf-8');
    if (request.url !== '/game') return send(404, { error: 'Not found' });
    if (request.method === 'GET') return send(200, game);
    if (request.method !== 'POST' || request.headers['content-type'] !== 'application/json') {
      return send(415, { error: 'Expected a JSON request' });
    }
    let body = '';
    for await (const part of request) {
      body += part;
      if (body.length > 1024) return send(413, { error: 'Request too large' });
    }
    let input;
    try { input = JSON.parse(body); } catch { return send(400, { error: 'Invalid JSON' }); }
    if (!input || !['move', 'save', 'new'].includes(input.action) ||
        !Number.isInteger(input.revision) ||
        (input.action === 'move' && !Object.hasOwn(vectors, input.direction))) {
      return send(400, { error: 'Invalid game action' });
    }
    const result = await save(input.action, input.direction, input.revision);
    return send(result.conflict ? 409 : 200, result.game);
  } catch (error) {
    console.error(error.message);
    if (!response.headersSent) send(500, { error: 'Save unavailable. The last confirmed game is intact.' });
  }
});
server.listen(Number(process.env.PORT || 3000), process.env.HOST || '127.0.0.1');
