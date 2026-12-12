import test from 'node:test';
import assert from 'node:assert/strict';
import stringWidth from 'string-width';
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
  assert.match(lines[2], /^Last good 2 links, 12\/1[12] \d{2}:\d{2}$/);
  assert.ok(lines[2].length <= 30);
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
  assert.match(briefLines([known, added]).join('\n'), /1 known.*Earlier 12\/1[12].*1\/2 new.*Sea/s);
});

test('unseen arrivals survive more than a full window of later checks', () => {
  const seen = [{...first, delivery_total: 8}];
  const latest = {...first, id: 'latest', new_count: 0, delivery_total: 9, last_added: first};
  assert.equal(deliveryBadge(seen, [latest]), '1 new article · Esc to list');
  assert.equal(deliveryBadge([latest], [latest]), '');
  assert.match(briefLines([latest], {width: 91}).join(' '), /Latest check.*2 known.*Earlier.*Night sky/);
  const narrow = briefLines([latest], {width: 30});
  assert.match(narrow[2], /^Earlier .* · 1\/2 new · Nig…$/);
  assert.equal(stringWidth(narrow[2]), 30);
  assert.doesNotMatch(deliveryBadge([latest], [{...latest, id: 'known'}]), /1 new/);
});

test('a definite failure and an unconfirmed check retain both statuses at narrow width', () => {
  const failed = {...pending, status: 'failed', finished: pending.started + 4};
  const lost = {...failed, id: 'other', topic: 'sea', name: 'Sea', status: 'interrupted'};
  for (const pair of [[failed, lost], [lost, failed]]) {
    const badge = deliveryBadge([], pair);
    assert.match(badge, /failed.*interrupted/i);
    assert.ok(badge.length <= 30);
    const lines = briefLines([...pair, first]);
    assert.match(lines.join(' '), /failed/i);
    assert.match(lines.join(' '), /interrupted/i);
    assert.ok(lines.length <= 4);
    const mixed = deliveryBadge([], [...pair, {...first, topic: 'sun'}]);
    assert.match(mixed, /1 new.*failed.*interrupted/);
    assert.ok(mixed.length <= 30);
  }
});

test('previous coverage, date and time fit the 30-column content area', () => {
  const finished = new Date(2026, 11, 11, 17, 59).getTime() / 1000;
  for (const count of [0, 1, 3]) {
    const prior = {...first, count, finished};
    const lines = briefLines([{...pending, status: 'failed', last_good: prior}]);
    assert.equal(lines[2], 'Last good ' + count + (count === 1 ? ' link' : ' links') + ', 12/11 17:59');
    assert.ok(lines[2].length <= 30);
  }
});

test('a quiet third topic cannot hide a failure and an interrupted check', () => {
  const sea = {...first, id: 'recent', topic: 'sea', name: 'Sea', count: 0, new_count: 0};
  const lost = {...pending, name: 'Sky', status: 'interrupted', last_good: first};
  const failed = {...pending, id: 'sun', name: 'Sun', topic: 'sun', status: 'failed'};
  for (const issues of [[failed, lost], [lost, failed]]) {
    const buried = [{...sea, unresolved: issues}];
    const recent = [sea, ...issues, first];
    for (const checks of [recent, buried]) {
      assert.equal(deliveryBadge([first], checks), 'Failed + interrupted · Esc');
      const lines = briefLines(checks);
      assert.equal(lines.length, 4);
      assert.match(lines.join(' '), /Interrupted.*Sky/);
      assert.match(lines.join(' '), /Failed.*Sun/);
      assert.match(lines.join(' '), /Sky · 2 on 12\/1[12]/);
      assert.ok(lines.every(line => line.length <= 30));
    }
    assert.equal(deliveryBadge(recent, buried), '');
    assert.equal(deliveryBadge(buried, buried), '');
    assert.doesNotMatch(deliveryBadge(buried, [{...sea, id: 'other', unresolved: issues}]), /interrupted|failed/i);
  }
});

test('an older unresolved interruption keeps its prior coverage without another dispatch', () => {
  const lost = {...pending, status: 'interrupted', last_good: first};
  const quiet = {...first, id: 'sea', topic: 'sea', name: 'Sea', new_count: 0, unresolved: [lost]};
  assert.equal(deliveryBadge([first], [quiet]), 'Check interrupted · Esc');
  assert.match(briefLines([quiet]).join(' '), /Interrupted.*Night sky.*Last good 2 links/);
  assert.doesNotMatch(briefLines([{...first, id: 'recovered'}, quiet]).join(' '), /Interrupted/);
});

test('an unusable optional issue cannot replace a valid current receipt', () => {
  for (const unresolved of [[null], 'malformed', [{status: 'failed'}], [first]]) {
    const latest = [{...first, unresolved}];
    assert.deepEqual(briefLines(latest), briefLines([first]));
    assert.equal(deliveryBadge([], latest), '1 new article · Esc to list');
  }
});

test('both faults keep their own previous count and date on a narrow list', () => {
  const last = {...first, finished: new Date(2026, 11, 11, 17, 59).getTime() / 1000};
  const lost = {...pending, name: 'Satellite weather', status: 'interrupted', last_good: last};
  const fog = {...pending, id: 'f', topic: 'fog', name: '沿岸地域の濃霧と気象警報', status: 'failed',
    last_good: {...last, count: 1, finished: new Date(2026, 11, 9, 6).getTime() / 1000}};
  const sea = {...first, id: 's', topic: 'sea', name: 'Sea', count: 0, new_count: 0};
  for (const pair of [[lost, fog], [fog, lost]]) {
    const narrow = briefLines([sea, ...pair], {width: 30});
    assert.equal(narrow.length, 4);
    assert.match(narrow.join('\n'), /Interrupted · Sa… · 2 on 12\/11/);
    assert.match(narrow.join('\n'), /Failed · 沿.*… · 1 on 12\/9/);
    const latest = briefLines(pair, {compact: true});
    assert.equal(latest.length, 4);
    assert.match(latest[2], pair[0] === lost ? /Last good 2 links, 12\/11/ : /Last good 1 link, 12\/9/);
    assert.equal(latest[3], narrow[3]);
    for (const line of [...narrow, ...latest]) assert.ok(stringWidth(line) <= 30, line);
    const wide = briefLines([sea, ...pair], {width: 91}).join('\n');
    assert.ok(wide.includes(lost.name) && wide.includes(fog.name));
    assert.doesNotMatch(wide, /…/);
  }
});

test('short labels make room for the filtered Inbox route only where necessary', () => {
  const added = {...first, id: 'one', count: 1};
  const quiet = {...first, id: 'empty', count: 0, new_count: 0};
  for (const [checks, label] of [
    [[quiet, first], 'Latest · 0 found'],
    [[first], '1 new · 2 found'],
    [[added], '1 new article'],
    [[quiet], 'No new · 0 found'],
    [[pending], 'Checking sources…'],
    [[{...pending, status: 'failed'}], 'Collection failed'],
    [[{...pending, status: 'interrupted'}], 'Check interrupted'],
  ]) {
    const full = briefLines(checks);
    const compact = briefLines(checks, {width: 30, compact: true});
    assert.equal(compact[0], label);
    assert.deepEqual(compact.slice(1), full.slice(1));
    assert.ok(stringWidth('i Inbox · ' + label) <= 30);
    assert.equal(briefLines(checks, {width: 91, compact: true})[0], full[0]);
  }
});

test('topic clipping respects emoji modifiers and combining marks before the prior date', () => {
  const fog = {...pending, name: 'Mist', status: 'failed'};
  const latest = {...first, topic: 'sea'};
  for (const [name, expected] of [['👋🏽🌧️ Rain', '👋🏽…'], ['e\u0301e\u0301e\u0301 Weather', 'e\u0301e\u0301…']]) {
    const lost = {...pending, id: 'x', topic: 'x', name, status: 'interrupted',
      last_good: {...first, finished: new Date(2026, 11, 11, 17, 59).getTime() / 1000}};
    const lines = briefLines([latest, fog, lost], {width: 30});
    assert.equal(lines[3], 'Interrupted · ' + expected + ' · 2 on 12/11');
    assert.equal(stringWidth(lines[3]), 30);
  }
});
