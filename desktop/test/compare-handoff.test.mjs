import test from 'node:test';
import assert from 'node:assert/strict';
import stringWidth from 'string-width';
import {view} from '../compare-view.mjs';

const pair = {
  rule:'exact',file:'a.py',run:'b'.repeat(32),digest:'c'.repeat(64),
  loss:{id:'q006',title:'blue crochet hook case without hooks',actual:'Wrong kit',expected:'Empty case'},
  pin:{id:'q002',title:'atlas sewing machine',actual:'Atlas machine',expected:'Atlas machine'},
  offer:{model:'gpt-5.6-luna',prompt:'One private preview',cli:{path:'/cli'},digest:'abc'}
};
for (const width of [30,91]) {
  function screen(panel,props={}) {
    const {lines,keys}=view({panel,pair,result:{},...props},width);
    for (const key of keys) assert.ok(stringWidth(key)<=width,key);
    return [...lines.slice(0,(width===30?14:24)-keys.length).map(([text])=>text),...keys].join('\n');
  }
  test('Two separate actions before disclosure, then review and return at '+width,()=>{
    const preview=screen('repair');
    for(const text of ['q006','q002','a.py','Codex','quota','c Ask Codex','Enter save','2 cases'])
      assert.ok(preview.includes(text),preview);
    assert.match(screen('payload'),/One private preview/);
    for (const item of ['Wrong kit','Empty case','Atlas machine']) assert.ok(preview.includes(item),preview);
    assert.match(preview,/Fresh Codex job/);
    const waiting=screen('saved',{task:{phase:'working'}});
    assert.match(waiting,/Codex working/);
    assert.doesNotMatch(waiting,/c Ask Codex|Enter run|Nothing sent/);
    const ready=screen('saved',{task:{phase:'ready',summary:'Fix exclusions.'}});
    assert.match(ready,/Fix ready/);
    assert.match(ready,/Enter review diff/);
    assert.doesNotMatch(ready,/Enter run|c Ask Codex|Nothing sent/);
    for (const phase of ['declined','interrupted','failed']) {
      const blocked=screen('saved',{task:{phase}});
      assert.doesNotMatch(blocked,/Enter run|c Ask Codex|Enter review diff|Nothing sent/);
    }
    const unarmed=screen('repair',{pair:{...pair,offer:null,unavailable:'No CLI'}});
    assert.doesNotMatch(unarmed,/c Ask Codex/);
    assert.match(unarmed,/Enter save/);
  });
}
