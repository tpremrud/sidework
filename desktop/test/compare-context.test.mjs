import assert from 'node:assert/strict';
import test from 'node:test';
import {view} from '../compare-view.mjs';

for (const width of [30,91]) {
  test('A passing pair can fail in the full suite under the same rule at '+width, () => {
    const job = {id:'trial',name:'Selector',passed:7,previous_lost:1,previous_gained:3,metrics:{}};
    const rows = [{id:'probe1',ok:false,outcome:'lost'}, {id:'root',ok:true}];
    const result = {name:'CI',run:'12345678',parent:'abcdefgh',changed:'trial',jobs:[job],rows,
      rule:'standard',graded:['standard'],count:9,pair_rule:'standard',receipt:'x',
      pair_check:{rows:[{id:'root',ok:true},{id:'probe1',ok:true}]}};
    const show = panel => view({panel,result,job,row:rows[1]},width).lines.map(([s])=>s).join('\n');
    assert.match(show('card'),/Pair pass → full suite fail/);
    assert.match(show('card'),/x losses/);
    assert.match(show('info'),/Pair · probe1 · Pass → Fail/);
    assert.match(show('info'),/Pair · root · Pass → Pass/);
    rows[0].ok = true;
    assert.match(show('card'),/Pair passed · full suite done/);
    assert.doesNotMatch(show('info'),/Pass → Fail/);
  });
}
