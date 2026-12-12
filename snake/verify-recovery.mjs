import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {basename, join, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');

// Pin all eight inputs per recording, including metadata outside the board and save checks.
// Each digest covers the eight fixed-width SHA-256 strings in readTrial's file order.
const recordings = [
  'd7c2aa9f8a003f874294931dcbbce9575a1b5c2dc0b6b2456b6dd1528e26debf',
  '2bc2965fa03de2df726510912c67e638512ada0732166978422617580cd75612',
  'd0a29ae67be09d871b448b1090bb7a4c2312a3fa88c7611acd2fff1fa5c195e1',
];

// Construct the expected canvas independently, one scanline at a time.
export function boardHash({body, food}) {
  const pixels = Buffer.alloc(360 * 360 * 4);
  for (let y = 0; y < 360; y++) {
    for (let x = 0; x < 360; x++) {
      const cell = 18 * Math.floor(y / 20) + Math.floor(x / 20);
      const edge = Math.min(x % 20, y % 20, 19 - x % 20, 19 - y % 20);
      let rgba = edge === 0 ? 0 : 0x223227ff;
      if (cell === food && edge >= 4) rgba = 0xeb956bff;
      if (body.includes(cell) && edge >= 2) rgba = cell === body[0] ? 0xc4f5abff : 0x7db487ff;
      pixels.writeUInt32BE(rgba, 4 * (360 * y + x));
    }
  }
  return hash(pixels);
}

function checkFrame(frame, bytes) {
  assert.equal(hash(bytes), frame.save, 'Save digest differs');
  const game = JSON.parse(bytes);
  assert.deepEqual(frame.game, game, 'Browser state differs from Disk');
  assert.equal(frame.score, 'Score ' + game.score);
  assert.equal(frame.control, 'Resume', 'Game is not paused');
  assert.equal(frame.canvas, boardHash(game), 'Rendered board differs from Disk');
  return game;
}

export function checkRestore(trace, saved, restored) {
  const {before, after} = trace;
  assert.ok(['Archil', 'Local simulation'].includes(trace.source));
  for (const frame of [before, after]) {
    assert.match(frame.sandbox, /^[a-f0-9]{16}$/);
    assert.match(frame.location, /^[a-f0-9]{64}$/);
    assert.match(frame.browser, /^[a-f0-9]{16}$/);
  }
  assert.notEqual(before.sandbox, after.sandbox, 'Only a restart');
  assert.notEqual(before.browser, after.browser, 'Browser was reused');
  assert.equal(before.location, after.location, 'Save path changed');
  assert.equal(before.emptyContext, true);
  assert.equal(before.posts, 3);
  assert.equal(after.emptyContext, true);
  assert.equal(after.posts, 0);
  assert.ok(Number.isSafeInteger(after.stillMs) && after.stillMs >= 750);
  assert.equal(after.stillCanvas, after.canvas);
  assert.equal(trace.stoppedDigest, hash(saved), 'Stopped save differs');
  assert.equal(trace.beforeLaunchDigest, hash(saved), 'Pre-launch save differs');
  assert.ok(saved.equals(restored), 'Save bytes changed');
  const game = checkFrame(before, saved);
  assert.deepEqual(checkFrame(after, restored), game);
  assert.equal(before.status, 'Saved · moves 2');
  assert.equal(after.status, 'Restored · moves 2');
  assert.equal(game.direction, game.food === 148 ? 'down' : 'up');
  const head = game.direction === 'up' ? 148 : 184;
  assert.deepEqual(game, {body: [head, 166, 165, 164], direction: game.direction, food: game.food,
    moves: 2, score: 1, revision: 3, phase: 'playing'});
  assert.ok(Number.isInteger(game.food) && game.food >= 0 && game.food < 324 && ![...game.body, 163].includes(game.food));
  return game;
}

function ordered(times) {
  let previous = 0;
  for (const time of times) {
    const ms = Date.parse(time);
    assert.ok(ms >= previous && new Date(ms).toISOString() === time, 'Missing or out-of-order time');
    previous = ms;
  }
}

// Replay only observations that can support a claim about this exact run.
function checkOperations(raw, trace, saved, continued) {
  const {before, after, next, times} = trace;
  const rows = raw.toString().trim().split('\n').map(line => JSON.parse(line));
  ordered(rows.map(row => row.utc));
  const log = rows.filter(row => !['upload', 'tunnel', 'mounted-sha'].includes(row.kind));
  let cursor = 0;
  function take(kind, fields = {}) {
    const row = log[cursor++];
    assert.equal(row?.kind, kind);
    for (const [key, value] of Object.entries(fields)) assert.equal(row[key], value, kind + ' ' + key);
    return row.utc;
  }
  function disk(stage, bytes) {
    return take('independent-read', {stage, digest: hash(bytes), bytes: bytes.length});
  }
  function launch({sandbox: id}, digest) {
    take('lock');
    const attempt = take('create-attempt');
    const created = take('created', {id, status: 'running'});
    const mounted = take('mounted-hash', {id, digest});
    const command = take('app', {id});
    return {attempt, created, mounted, command};
  }
  function stop({sandbox: id, save: digest}, opening, lastAction) {
    const read = take('stopped-sha');
    take('release');
    const {started, ended} = log[cursor];
    const confirmed = take('confirmed-stop', {id, digest});
    ordered([opening.attempt, started, opening.command, lastAction, ended, read, confirmed]);
    return confirmed;
  }

  take('registration');
  take('target-verified');
  take('browser-start', {browser: before.browser, emptyContext: true});
  take('reserve-prefix');
  take('exclusive-prefix', {location: before.location});
  const original = launch(before, null);
  const first = disk('saved', saved);
  const closed = take('browser-closed', {browser: before.browser});
  const stopped = stop(before, original, times.stopRequested);
  const stable = disk('stopped', saved);
  const removed = take('retired', {id: before.sandbox});
  const cold = take('browser-start', {browser: after.browser, emptyContext: true});
  const replacement = launch(after, before.save);
  const {created, mounted, command} = replacement;
  const ready = take('mounted-hash', {id: after.sandbox, digest: before.save});
  const untouched = disk('before input', saved);
  const move = disk('advanced', continued);
  const final = stop(next, replacement, times.advanced);
  const persisted = disk('after final stop', continued);
  take('browser-closed', {browser: after.browser});
  take('retired', {id: after.sandbox});
  take('cleanup');
  const cleaned = take('cleaned');
  assert.equal(cursor, log.length);
  assert.equal(created, times.created);
  ordered([first, times.saved, closed, times.stopRequested, stopped, times.stopped, stable, removed,
    times.retired, cold, created, mounted, times.checked, command, ready, times.opened, untouched,
    times.verified, move, times.advanced, final, times.stoppedAgain, persisted, cleaned, times.cleaned]);
  assert.ok(Date.parse(times.verified) - Date.parse(untouched) + 1 >= after.stillMs);
}

function checkHistory(history, {before, after, next, times}) {
  const {events} = history;
  assert.equal(history.status, 'stopped');
  assert.equal(history.saveFile, 'game.json');
  ordered(events.map(event => event.time));
  assert.deepEqual(events.map(event => event.phase), [
    'Open requested', 'Sandbox launched', 'Private preview opened', 'Save observed on Disk', 'Sandbox stopped',
    'Open requested', 'Sandbox launched', 'Save checked before launch', 'Saved file restored',
    'Private preview opened', 'Saved progress changed', 'Sandbox stopped',
  ]);
  for (const [index, event] of events.entries()) {
    const frame = index < 5 ? before : index < 10 ? after : next;
    if (event.phase !== 'Open requested') assert.equal(event.sandboxId, frame.sandbox);
    if ([3, 4, 7, 8, 10, 11].includes(index)) {
      assert.equal(event.sha256, frame.save);
      if (event.phase !== 'Sandbox stopped') assert.equal(event.detail, 'game.json · SHA-256 ' + frame.save);
    }
  }
  assert.equal(events[7].time, times.checked);
  assert.equal(events[9].time, times.opened);
  ordered([times.stopRequested, events[4].time, times.stopped, times.retired, events[5].time,
    times.created, events[6].time, times.checked, times.advanced, events[11].time, times.stoppedAgain]);
}

function checkRejection(trace, saved, copy, rejection) {
  const {index, digest, kind, utc} = rejection;
  assert.equal(kind, 'one-byte-rejected');
  assert.equal(digest, hash(copy));
  assert.equal(index, saved.indexOf('"revision":3') + 11);
  const expected = Buffer.from(saved);
  expected[index] ^= 1;
  assert.ok(expected.equals(copy), 'The negative control must flip exactly one byte');
  assert.throws(() => checkRestore(trace, saved, copy), /Save bytes changed/);
  ordered([trace.times.cleaned, utc]);
}

async function readTrial(folder) {
  folder = resolve(folder);
  const files = ['trace.json', 'saved.json', 'restored.json', 'next.json', 'operations.ndjson',
    'history.json', 'rejected-copy.json', 'rejection.json'];
  const inputs = await Promise.all(files.map(name => readFile(join(folder, name))));
  const [raw, saved, restored, continued, log, history, copy, rejection] = inputs;
  const trace = JSON.parse(raw);
  assert.equal(trace.source, 'Archil');
  assert.equal(trace.revision, '41d7414edfa28b5f71ad7946cef5e1990db8a5f4');
  assert.ok(Number.isSafeInteger(trace.trial) && trace.trial >= 1 && trace.trial <= recordings.length);
  if (/^trial-\d+$/.test(basename(folder))) assert.equal(basename(folder), 'trial-' + trace.trial);
  checkRejection(trace, saved, copy, JSON.parse(rejection));
  const game = checkRestore(trace, saved, restored);
  const {after, next, times, elapsedMs} = trace;
  assert.equal(next.sandbox, after.sandbox);
  assert.equal(next.location, after.location);
  assert.equal(next.browser, after.browser);
  assert.equal(next.emptyContext, true);
  assert.equal(next.status, 'Moves 3');
  assert.equal(next.posts, 1);
  const direction = game.food === game.body[0] + 1 ? game.direction : 'right';
  const head = game.body[0] + {up: -18, down: 18, right: 1}[direction];
  assert.deepEqual(checkFrame(next, continued), {
    ...game, body: [head, ...game.body.slice(0, 3)], direction, moves: 3, revision: 4,
  });
  assert.equal(trace.finalDigest, hash(continued));
  checkOperations(log, trace, saved, continued);
  checkHistory(JSON.parse(history), trace);
  const wallMs = Date.parse(times.verified) - Date.parse(times.stopRequested);
  assert.ok(Number.isSafeInteger(elapsedMs) && elapsedMs > 0 && Math.abs(wallMs - elapsedMs) <= 2);
  assert.equal(trace.cleanup, 'Both sandboxes and save directory removed');
  assert.equal(hash(inputs.map(hash).join('')), recordings[trace.trial - 1], 'Recording changed');
  return {number: trace.trial, elapsedMs};
}

async function verifyBatch(folders) {
  const times = new Map();
  for (const folder of folders) {
    const {number, elapsedMs} = await readTrial(folder);
    assert.ok(!times.has(number), 'Duplicate trial');
    times.set(number, elapsedMs);
  }
  return [...times.values()].map(ms =>
    'Recorded · Archil · Same paused board and save in a new sandbox · Move 2 → 3 · ' +
    ms + ' ms · Altered copy rejected').join('\n');
}

export function verifyRecovery(folder) {
  return verifyBatch([folder]);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const folders = process.argv.slice(2);
    if (!folders.length) {
      for (const n of [1, 2, 3]) folders.push(fileURLToPath(new URL('./recovery/trial-' + n, import.meta.url)));
    }
    console.log(await verifyBatch(folders));
  } catch {
    console.error('Recovery not verified. Check the trace, board and saved bytes.');
    process.exitCode = 1;
  }
}
