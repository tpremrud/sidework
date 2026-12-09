import test from 'node:test';
import assert from 'node:assert/strict';
import {returnRows} from '../brief-data.mjs';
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
