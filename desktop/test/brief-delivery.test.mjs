import test from 'node:test';
import assert from 'node:assert/strict';
import {briefLines, deliveryBadge} from '../brief-delivery.mjs';

const first = {id: 'first', name: 'Night sky', topic: 'night sky', status: 'ready',
  started: 1797062100, finished: 1797062103, count: 2, new_count: 1};
const pending = {...first, id: 'next', status: 'collecting', started: first.started + 3600,
  finished: null, count: 0, new_count: null};

test('one badge stays until the list has shown the arrival', () => {
  const next = {...first, id: 'next'};
  const seen = [pending, first];
  assert.equal(deliveryBadge(seen, [next, first]), '1 new article · Esc to list');
  assert.equal(deliveryBadge([first], [next, first]), '1 new article · Esc to list');
  assert.equal(deliveryBadge([next, first], [next, first]), '');
  assert.equal(deliveryBadge([], [next, first]), '2 new articles · Esc to list');
});

test('a slow or failed check cannot pose as a quiet day', () => {
  assert.equal(deliveryBadge([first], [pending, first]), 'Checking sources…');
  const failed = {...pending, status: 'failed', finished: pending.started + 10};
  assert.equal(deliveryBadge([pending, first], [failed, first]), 'Collection failed · Esc');
  assert.equal(deliveryBadge([first], [{...pending, status: 'interrupted'}, first]),
    'Check interrupted · Esc');
});

test('the inbox distinguishes new, known, no results and older receipts', () => {
  assert.deepEqual(briefLines([]), []);
  assert.equal(briefLines([first])[0], '1 new article · 2 found');
  assert.equal(briefLines([{...first, new_count: 0}])[0], 'No new articles · 2 known');
  assert.equal(briefLines([{...first, count: 0, new_count: 0}])[0], 'No new articles · 0 found');
  assert.equal(briefLines([{...first, count: 1, new_count: null}])[0], '1 source returned');
  assert.equal(briefLines([{...first, count: 2, new_count: null}])[0], '2 sources returned');
});

test('the last good date stays separate from a failed check and a long topic', () => {
  const failure = {...pending, name: 'name'.repeat(30), status: 'failed',
    finished: pending.started + 30, note: 'private provider detail'};
  const lines = briefLines([failure, first]);
  assert.equal(lines[0], 'Collection failed');
  assert.match(lines[1], /Dec 1[12].*name/);
  assert.equal(lines[2], 'Last good · ' + briefLines([first])[1].split(' · ')[0]);
  assert.deepEqual(briefLines([{...failure, last_good: first}]), lines);
  assert.doesNotMatch(lines.join(' '), /private/);
});

test('an unavailable initial list is different from an empty inbox', () => {
  assert.equal(deliveryBadge(null, [first]), '');
  assert.equal(deliveryBadge([first], null), '');
  assert.equal(deliveryBadge([], [first]), '1 new article · Esc to list');
});

test('a second topic finishing empty cannot hide an interruption or its last good time', () => {
  const lost = {...pending, status: 'interrupted', finished: pending.started + 4};
  const sea = {...first, id: 'sea', name: 'Sea', topic: 'sea', count: 0, new_count: 0};
  for (const pair of [[sea, lost], [lost, sea]]) {
    assert.equal(deliveryBadge([first], [...pair, first]), 'Check interrupted · Esc');
    const report = briefLines([...pair, first]).join('\n');
    assert.match(report, /[Ii]nterrupted/);
    assert.match(report, /Night sky/);
    assert.match(report, /Last good/);
    assert.doesNotMatch(report, /No new/);
  }
  const recovered = {...first, id: 'later'};
  assert.doesNotMatch(briefLines([sea, recovered, lost, first]).join('\n'), /interrupted/i);
});

test('one compact badge reports new work alongside a failed check in either order', () => {
  const failed = {...pending, status: 'failed', finished: pending.started + 4};
  const added = {...first, id: 'sea', name: 'Sea', topic: 'sea'};
  for (const pair of [[added, failed], [failed, added]]) {
    assert.equal(deliveryBadge([first], [...pair, first]), '1 new · 1 failed · Esc');
  }
  const known = {...first, id: 'already', count: 1, new_count: 0};
  assert.equal(deliveryBadge([], [known, added]), '1 new article · Esc to list');
  assert.match(briefLines([known, added]).join('\n'), /1 known.*1 added.*Sea/s);
});

test('unseen arrivals survive more than a full window of later checks', () => {
  const seen = [{...first, delivery_total: 8}];
  const latest = {...first, id: 'latest', new_count: 0, delivery_total: 9, last_added: first};
  assert.equal(deliveryBadge(seen, [latest]), '1 new article · Esc to list');
  assert.equal(deliveryBadge([latest], [latest]), '');
  assert.match(briefLines([latest]).join(' '), /Latest check.*2 known.*Earlier.*Night sky/);
  assert.doesNotMatch(deliveryBadge([latest], [{...latest, id: 'known'}]), /1 new/);
});
