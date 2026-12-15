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

test('Phone preview preserves the distinction the repair depends on',()=>{
  const q={...pair,
    loss:{...pair.loss,actual:'p61 · Crochet hook case with hooks'},
    pin:{...pair.pin,actual:'p22 · Sewing machine',expected:'Any Exact e.g. p22 · Sewing machine'}};
  const row={snippet:'Crochet hook case with hooks',reference:'p60 · Travel case for crochet hooks without tools'};
  const {lines,keys}=view({panel:'repair',pair:q,row,result:{}},30);
  const first=lines.slice(0,14-keys.length).map(([s])=>s).join('\n');
  for (const fact of ['q006','without hooks','with hooks','without tools','q002','atlas','Sewing machine','Uses quota','a.py'])
    assert.ok(first.includes(fact),first);
  assert.match(keys[0],/^Enter save/);
  assert.match(keys[1],/^c Ask Codex/);
});

test('Diff shortens only the generated destination filename and retains the full source hash',()=>{
  const hash='a'.repeat(64);
  const plan={backend:'local',calls:0,count:8,cap_usd:'0',changed:'a',digest:'d'.repeat(64),
    candidates:[{id:'a',sha256:hash}],diff:'--- a.py\n+++ '+hash+'.py\n@@ -1 +1 @@\n-return a\n+++ '+hash+'.py'};
  const {lines}=view({panel:'revision',plan,proposal:true,pair,result:{rule:'exact',run:pair.run},path:'/saved/'+hash+'.py'},30);
  const first=lines.slice(0,13).map(([s])=>s).join('\n');
  assert.match(first,/\+\+\+ Proposed a\.py\n@@/);
  assert.match(first,/-return a/);
  const whole=lines.map(([s])=>s).join('').replace(/\s/g,'');
  assert.ok(whole.includes('-returna+++'+hash+'.py'));
  assert.ok(whole.includes('Source·'+hash));
});

test('A long Codex explanation leaves both reviewed cases visible on the narrow screen',()=>{
  const summary='Use the words after a negative expression to avoid kits when the shopper wants a case without the tools. Keep the score for ordinary queries.';
  const {lines,keys}=view({panel:'saved',result:{},task:{phase:'ready',summary},pair},30);
  const first=lines.slice(0,14-keys.length).map(([s])=>s).join('\n');
  for (const fact of ['Fix ready','Original project unchanged','q006','without hooks','q002','atlas sewing machine'])
    assert.ok(first.includes(fact),first);
  assert.match(keys[0],/Enter review diff/);
  assert.ok(lines.map(([s])=>s).join(' ').includes(summary));
});
