import test from 'node:test';
import assert from 'node:assert/strict';
import {returnRows, selectedCard} from '../brief-data.mjs';
function run(id,status,sequence,kind='check',task='Right-wall test') {
  return {id,status,sequence,kind,project:'Snake',task};
}
test('a missed recovery retains both runs even after a subsequent success',()=>{
  const runs=[run('m','failed',1),run('t','ready',2),run('w','ready',3)];
  const [card]=returnRows(runs,new Set(['m']));
  assert.equal(card.headline,'Right-wall test · recovered');
  assert.equal(card.previous.id,'m');
  assert.equal(card.run.id,'t');
  assert.equal(card.latest.id,'w');
  const [next]=returnRows(runs,new Set(card.ackIds));
  assert.equal(next.changed,false);
  assert.equal(next.headline,'Right-wall test · latest ready');
});
test('syncing does not unblock an invalid project check',()=>{
  const rows=returnRows([run('a','invalid',1),run('b','ready',2,'sync')],new Set(['a']));
  assert.equal(rows[0].headline,'Right-wall test · invalid');
  assert.equal(rows[1].headline,'Project sync · ready');
});

test('a successful retry of an acknowledged failure is shown as recovered once', () => {
  const failed = {...run('snake', 'failed', 1), attempt: 1};
  const [first] = returnRows([failed], new Set());
  const seen = new Set(first.ackIds);

  const queued = {...failed, status: 'queued'};
  const running = {...failed, status: 'running', attempt: 2};
  for (const retry of [queued, running]) {
    const [pending] = returnRows([retry], seen);
    assert.equal(pending.changed, false);
    assert.equal(pending.ackIds?.length ?? 0, 0);
  }

  const recovered = {...running, status: 'ready'};
  const [success] = returnRows([recovered], seen);
  assert.equal(success.headline, 'Right-wall test · recovered');
  assert.equal(success.changed, true);
  const [next] = returnRows([recovered], new Set([...seen, ...success.ackIds]));
  assert.equal(next.headline, 'Right-wall test · latest ready');
  assert.equal(next.changed, false);
});

test('selection tracks the task, keeps pending work distinct and never jumps to a different project', () => {
  const done = run('finished', 'ready', 1);
  const started = run('next', 'running', 2);
  const [pending, finished] = returnRows([done, started], new Set(['finished']));
  const unrelated = {...run('other', 'failed', 4), project:'Archive'};
  const next = {...started, status:'ready'};
  const later = run('later', 'running', 3);
  const rows = returnRows([next, unrelated, later], new Set());
  for (const choice of [pending, finished]) {
    assert.equal(selectedCard(rows, choice).id, 'next');
    assert.equal(selectedCard(returnRows([unrelated], new Set()), choice), undefined);
  }
  assert.equal(selectedCard(returnRows([done, later], new Set()), pending).id, 'later');
});
