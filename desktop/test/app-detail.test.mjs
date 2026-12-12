import assert from 'node:assert/strict';
import test from 'node:test';
import {appDetail} from '../app-detail.mjs';

const oldId = 'sbx-0000000000123456';
const newId = 'sbx-0000000000abcdef';
const digest = '1234abcd'.repeat(8);

function trace(restart = false) {
  const next = restart ? oldId : newId;
  return [
    ['Save observed on Disk', oldId, digest],
    ['Sandbox stopped', oldId, digest],
    ['Open requested'],
    [restart ? 'Sandbox restarted' : 'Sandbox launched', next],
    ['Save checked before launch', next, digest],
    ['Saved file restored', next, digest],
    ['Private preview opened', next],
  ].map(([phase, sandboxId, sha256], i) => ({
    phase, sandboxId, sha256, time: '2026-12-12T07:00:0' + i + '.000Z',
    detail: sha256 && phase !== 'Sandbox stopped' ? 'game.json · SHA-256 ' + sha256 : '',
  }));
}

function render(events, history = false, status = 'running') {
  const lines = [];
  appDetail(text => lines.push(text), {name: 'Snake', saveFile: 'game.json', status, events}, history);
  return lines.join('\n');
}

test('the outcome distinguishes replacement from restart and leaves IDs in history', () => {
  const overview = render(trace());
  assert.match(overview, /Same save · new sandbox/);
  assert.doesNotMatch(overview, /board|123456|abcdef|SHA-256/i);
  assert.match(render(trace(true)), /Same save · same sandbox/);
  const details = render(trace(), true);
  for (const value of ['123456', 'abcdef', '07:00:01', '07:00:04', digest, 'Run history']) {
    assert.ok(details.includes(value), value);
  }
});

test('damaged, failed or incomplete attempts cannot borrow the last successful verdict', () => {
  for (const breakTrace of [
    events => { events[0].time = '2026-12-13T01:01:01.000Z'; },
    events => { events[0].sha256 = '0'.repeat(64); },
    events => { events[1].sandboxId = 'sbx-99999999'; },
    events => { events[1].sha256 = '0'.repeat(64); },
    events => { events[4].detail = 'game.json · SHA-256 ' + 'f'.repeat(64); },
    events => { events[5].sandboxId = oldId; },
    events => { events[4].time = 'invalid'; },
    events => { events[3].phase = 'Sandbox restarted'; },
    events => { events.splice(1, 1); },
    events => { events.push(null); },
    events => { events.push({...events[2]}); },
    events => { events.pop(); },
  ]) {
    const events = trace();
    breakTrace(events);
    assert.doesNotMatch(render(events), /Same save/);
    assert.doesNotMatch(render(events, true), /Same save/);
  }
  assert.doesNotMatch(render(trace(), false, 'error'), /Same save/);
  const rejected = [...trace(), {phase: 'Preview unavailable', time: '2026-12-12T07:00:08.000Z',
    detail: 'Saved file changed while stopped.'}, {phase: 'Sandbox stopped', time: '2026-12-12T07:00:09.000Z'}];
  assert.match(render(rejected, false, 'error'), /Saved file changed/);
  assert.doesNotMatch(render(rejected, false, 'error'), /Same save/);
  assert.match(render([null], true), /Invalid event/i);
  const corrupted = trace();
  corrupted[4].sha256 = 'f'.repeat(64);
  assert.match(render(corrupted, true), /Save hashes disagree/);
  assert.doesNotMatch(render(corrupted, true), /Saved file restored/);
});

test('a later stop keeps the earlier match separate from new progress', () => {
  const events = trace();
  const changed = 'b'.repeat(64);
  events.push({phase: 'Saved progress changed', detail: 'game.json · SHA-256 ' + changed,
    sandboxId: newId, time: '2026-12-12T07:01:00.000Z', sha256: changed});
  events.push({phase: 'Sandbox stopped', sandboxId: newId, time: '2026-12-12T07:01:01.000Z', sha256: changed});
  const lines = render(events, false, 'stopped');
  assert.match(lines, /Same save · new sandbox/);
  assert.match(lines, /Progress saved again/);
  const unchanged = trace();
  unchanged.push({...unchanged[5], phase: 'Saved progress changed', time: events.at(-1).time});
  assert.doesNotMatch(render(unchanged), /Progress saved again/);
  events.at(-1).sha256 = digest;
  assert.doesNotMatch(render(events, false, 'stopped'), /Same save/);
  events[4].sandboxId = [newId];
  assert.match(render(events, false, 'stopped'), /Invalid event/);
});

test('an untracked app cannot present a prior stop as a current save', () => {
  const events = trace().slice(0, 2);
  const lines = [];
  appDetail(line => lines.push(line), {name: 'Counter', status: 'stopped', events}, false);
  assert.doesNotMatch(lines.join('\n'), /Save found/);
});

test('an incomplete check reports coverage without presenting an unverified restore', () => {
  for (const missing of [0, 1, 3, 4, 5, 6]) {
    const partial = trace();
    partial.splice(missing, 1);
    const details = render(partial, true);
    assert.match(details, /Incomplete · 5 of 6 events/);
    assert.doesNotMatch(details, /Same save|Saved file restored/);
  }
  const missingId = trace();
  delete missingId[5].sandboxId;
  assert.match(render(missingId), /Incomplete · 5 of 6 events/);
  assert.doesNotMatch(render(missingId, true), /Saved file restored/);
  assert.match(render(trace(), false, 'stopped'), /Incomplete · 6 of 7 events/);
  const unsigned = [...trace(), {...trace()[1], sandboxId: null, time: '2026-12-12T07:00:08.000Z'}];
  assert.match(render(unsigned, true, 'stopped'), /Incomplete · 6 of 7 events/);
  const mismatched = trace();
  mismatched[4].sandboxId = oldId;
  assert.match(render(mismatched), /Restore not verified/);
  assert.doesNotMatch(render(mismatched), /Incomplete|Same save/);
});

test('a launched preview after a verified stop still needs both save checks', () => {
  for (const restart of [true, false]) {
    const missing = trace(restart);
    missing.splice(4, 2);
    assert.match(render(missing, true), /Incomplete · 4 of 6 events/);
    const stopped = {...missing[1], sandboxId: missing[3].sandboxId, time: '2026-12-12T07:00:08.000Z'};
    const details = render([...missing, stopped], false, 'stopped');
    assert.match(details, /Incomplete · 5 of 7 events/);
    assert.doesNotMatch(details, /Same save|Save found/);
    const firstOpen = [...missing.slice(2), {...missing[0], sandboxId: stopped.sandboxId, time: '2026-12-12T07:00:07.000Z'}, stopped];
    assert.match(render(firstOpen, false, 'stopped'), /Save found on Archil Disk/);
    assert.doesNotMatch(render(firstOpen, true, 'stopped'), /Incomplete|Same save/);
  }
});
