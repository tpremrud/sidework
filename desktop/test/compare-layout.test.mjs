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
        const result = {backend,rule,count:8956,jobs:[base,job],run:'a'.repeat(32)};
        const row = {id:'q006',title:'Case',actual:'Kit',ok:false,outcome:'lost'};
        const {lines} = view({panel:'card',result,job,row},width);
        const top = lines.slice(0,4).map(([text])=>text).join('\n');
        assert.ok(top.includes(job.passed+'/8956') && top.includes(backend==='local'?'Local':'Archil'),top);
        assert.ok(top.includes(rule) && !top.includes('…'),top);
        if (exact) assert.ok(top.includes('143 gains · 136 losses') && top.includes('5681 · 30 critical'),top);
      });
    }
  }
}
