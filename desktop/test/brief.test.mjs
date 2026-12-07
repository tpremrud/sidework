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
