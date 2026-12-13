import test from 'node:test';
import assert from 'node:assert/strict';
import {view} from '../compare-view.mjs';

for (const width of [30,91]) {
  for (const backend of ['local','archil']) {
    for (const rule of ['exact','acceptable']) {
      test(`Full comparison fits ${width+4} columns · ${backend} · ${rule}`, () => {
        const exact = rule === 'exact';
        const base = {name:'Current',passed:exact?5681:7642,metrics:{}};
        const job = {name:'Keep brand',passed:exact?5688:7643,metrics:{},gained:143,lost:136,critical:30};
        const result = {backend,rule,count:8956,jobs:[base,job],graded:[rule],run:'a'.repeat(32)};
        const row = {id:'q006',title:'Case',actual:'Kit',ok:false,outcome:'lost'};
        const {lines} = view({panel:'card',result,job,row},width);
        const top = lines.slice(0,4).map(([text])=>text).join('\n');
        assert.ok(top.includes(job.passed+'/8956') && top.includes(backend==='local'?'Local':'Archil'),top);
        assert.ok(top.includes(rule) && !top.includes('…'),top);
        if (exact) {
          assert.ok(lines.some(([s])=>s.includes('143 gains · 136 losses')));
          const info = view({panel:'info',result,job,row},width);
          assert.ok(info.lines.some(([s])=>s.includes('5681 · 30 critical')));
        }
      });
    }
  }
}

for (const width of [30,91]) {
  test('Separate the original pair from the active revision grade at '+width, () => {
    const job = {id:'a',name:'Selector',metrics:{},passed:7,previous_lost:0,previous_gained:2};
    const rows = [{id:'probe1',ok:false,outcome:'lost'}, {id:'root',ok:true}];
    const result = {name:'CI',run:'12345678',parent:'abcdefgh',changed:'a',jobs:[job],rows,
      rule:'no-leaks',graded:['standard','no-leaks'],count:9,pair_rule:'standard',receipt:'x',
      pair_check:{rows:rows.map(({id})=>({id,ok:true}))}};
    const show = panel => view({panel,result,job,row:rows[0]},width).lines.map(([s])=>s).join('\n');
    assert.match(show('card'),/Original pair · standard/);
    assert.match(show('info'),/Pair · probe1 · Pass → Fail/);
    assert.match(show('info'),/Pair · root · Pass → Pass/);
    const menu = view({panel:'menu',index:3,runs:[{...result,status:'complete'}]},width);
    assert.ok(menu.lines.some(([s])=>s.includes('recorded')));
  });
}

test('Single gains and losses in the local search walkthrough', () => {
  const job = {name:'Keep brand',passed:7,metrics:{},gained:1,lost:1,critical:0};
  const result = {backend:'local',rule:'exact',count:8,jobs:[job],run:'a'.repeat(32)};
  const row = {id:'q005',title:'Backpack',actual:'Day pack',ok:false,outcome:'lost'};
  for (const width of [30,91]) {
    const {lines} = view({panel:'card',result,job,row},width);
    assert.ok(lines.some(([s])=>s.includes('1 gain · 1 loss')));
  }
});
