import test from 'node:test';
import assert from 'node:assert/strict';
import stringWidth from 'string-width';
import {view} from '../compare-view.mjs';

function fixture() {
  const base = {id:'base',name:'Current release',passed:5681,metrics:{}};
  const job = {id:'a',name:'Keep brand',passed:5738,gained:227,lost:170,critical:36,
    previous_gained:89,previous_lost:39,metrics:{}};
  const row = {id:'q1295',title:'beads without holes',ok:false,actual:'gray beads',snippet:'PH PandaHall 100pcs … Hole: 5mm',
    before:'Beads without holes',outcome:'lost',expected:'Solid beads'};
  const protectedRow = {id:'q002',title:'sewing machines husqvarna viking',ok:true,
    actual:'Jade 20 Sewing Machine',outcome:'kept'};
  const result = {backend:'archil',jobs:[base,job],count:8956,name:'Search',parent:'parent',
    changed:'a',rule:'exact',rules:['exact','acceptable'],graded:['exact'],pair_rule:'exact',
    rows:[row,protectedRow],pair_check:{rows:[{id:'q002',ok:true}]},
    policy:{kind:'search',verdict:'Hold',reason:'36 critical losses',checks:[{label:'No critical losses',ok:false}]}};
  return {panel:'card',job,result,row,protectedRow};
}

function render(state,width) {
  const {lines,keys} = view(state,width);
  const text = [...lines.map(([s])=>s),...keys];
  for (const line of text) assert.ok(stringWidth(line)<=width,line);
  if (state.panel==='card') assert.ok(text.length<=(width===30?14:24),text.join('\n'));
  return text.join('\n');
}

for (const width of [30,91]) {
  test('Decision and both cases survive a repair notice at '+width, () => {
    const state = fixture();
    state.repairNotice='Fix ready · t Review';
    const screen = render(state,width);
    assert.match(screen,/^HOLD.*36 critical losses/);
    for (const word of ['Current release','exact','5738/8956','FIX','q1295','Hole: 5mm',
      'KEEP','q002','Jade 20','x losses','a History',state.repairNotice]) assert.ok(screen.includes(word),screen);
    assert.ok(!screen.includes('r rule'));
    if (width===91) {
      assert.match(screen,/FIX.*KEEP/);
      assert.match(screen,/vs release.*227 gains.*170 losses/);
    }
    assert.match(render({...state,panel:'info'},width),/No critical losses/);
    state.result.policy=null;
    state.protectedRow.ok=false;
    delete state.repairNotice;
    const manual = render(state,width);
    assert.match(manual,/^REVIEW/);
    assert.match(manual,/CHECK/);
    assert.doesNotMatch(manual,/t Preview/);
  });
}

test('Cumulative receipts describe each recorded operation once', () => {
  const state = fixture();
  state.panel='trace';
  const worker = boot=>({state:'completed',exit:0,boot,started:'T1',finished:'T2'});
  const original = {jobs:{'producer-0':worker('base-boot'),'producer-1':worker('candidate-boot'),
    verify:worker('grade-boot')},verifier:'verify',staged_bytes:100};
  const grade = {...original,jobs:{...original.jobs,regrade:worker('regrade-boot')},verifier:'regrade'};
  const child = {jobs:{...grade.jobs,'producer-pair':worker('pair-boot'),
    'producer-revision':worker('revision-boot'),review:worker('review-boot')},verifier:'review',staged_bytes:124};
  state.result.history=[{phase:'Original',cloud:original},{phase:'Alternate',cloud:grade},{phase:'Repair',cloud:child}];
  state.result.cloud=child;
  for (const width of [30,91]) {
    const text = render(state,width);
    assert.match(text,/7 jobs · 7 exited 0/);
    assert.match(text,/124 bytes staged/);
    assert.match(text,/\+24 B for revision/);
    assert.equal(text.match(/base-boot/g)?.length,1);
    assert.match(text,/Reused Current release/);
    assert.match(text,/Regraded saved outputs/);
  }
});

test('Local history, missing cloud evidence and full source text', () => {
  const state = fixture();
  state.panel='trace';
  assert.match(render(state,30),/Archil.*unavailable/);
  state.result.backend='local';
  const history=render(state,30);
  assert.match(history,/Local run/);
  assert.match(history,/Reused Current release/);
  assert.doesNotMatch(history,/exited 0/);
  state.panel='detail';
  state.row.actual_full='Blue beads with a 5 mm hole and a waxed finish';
  assert.ok(render(state,30).split(/\s+/).join(' ').includes(state.row.actual_full));
});

test('CI policy and a visible selection at phone width', () => {
  const state = fixture();
  Object.assign(state.job,{name:'Skip leak probes',id:'swapped',passed:5});
  delete state.job.previous_lost;
  Object.assign(state.result,{parent:null,rule:'standard',backend:'local',count:9,policy:{
    kind:'ci',verdict:'Hold',reason:'2 required files missed',checks:[]}});
  state.result.jobs[0].name='Legacy glob';
  Object.assign(state.row,{title:'test/leakers/test_ink_pool.py',id:'probe1',actual:'Skip',snippet:null});
  const screen = render(state,30);
  for (const text of ['Skip leak probes','Legacy glob','probe1','test_ink_pool.py','t  Preview for Codex'])
    assert.ok(screen.includes(text),screen);
});

test('Recorded results support inspection and local export even after series cleanup', () => {
  const state = fixture();
  Object.assign(state.result,{parent:null,available_phases:[]});
  const frame = render(state,30);
  assert.match(frame,/t  Preview local/);
  assert.doesNotMatch(frame,/r rule|for Codex/);
  assert.match(render({...state,panel:'info'},91),/Exact → Irrelevant/);
  state.result.graded.push('acceptable');
  assert.match(render(state,30),/r rule/);
});

for (const width of [30,91]) {
  test('A different failed case does not inherit a successful pair at '+width, () => {
    const state = fixture();
    state.result.pair_check.rows.push({id:'q006',ok:true});
    state.row.reference='Old product without holes';
    state.row.expected='Any Exact e.g. Other product with holes';
    state.row.actual_full='Big beads with holes';
    const card = render(state,width);
    assert.match(card,/Prior pair/);
    if (width===30) assert.match(card,/\+57 vs release/);
    const detail = render({...state,panel:'detail'},width).split(/\s+/).join(' ');
    assert.match(detail,/Passed before · Old product without holes/);
    assert.match(detail,/Expected · Any Exact/);
    assert.ok(detail.indexOf('Old product') < detail.indexOf('Other product'));
    assert.match(detail,/Label example · Other product with holes/);
  });
}

test('Narrow search card explains a plausible result graded as a miss',()=>{
  const state=fixture();
  Object.assign(state.row,{id:'q005',title:'orange backpack',snippet:'Small orange day backpack',
    detail:'Substitute · nDCG@10 0.6876'});
  assert.match(render(state,30),/q005 · Substitute/);
});

for (const width of [30,91]) {
  test('A rejected repair explains the missed case and retires its queue at '+width,()=>{
    const job={id:'swapped',name:'Skip leak probes',state:'queued'};
    const result={backend:'local',name:'CI file selection',status:'pair_failed',count:9,
      run:'a'.repeat(32),parent:'parent',changed:job.id,rule:'standard',pair_rule:'standard',
      jobs:[{id:'base',name:'Legacy glob',state:'saved'},job,{id:'all',name:'All files',state:'saved'}],
      rows:[],pair_check:{rows:[
        {id:'root',ok:true,actual:'Include',expected:'Include'},
        {id:'probe1',ok:false,actual:'Skip',expected:'Include'}
      ]}};
    const state={panel:'card',result,job};
    const text=render(state,width);
    assert.match(text,/Pair failed · suite skipped/);
    assert.match(text,/probe1 · Fail[\s\S]*Got Skip · Need Include/);
    assert.match(text,/root · Pass · Include/);
    assert.match(text,/Full suite · 0\/9 graded/);
    assert.match(text,/Kept 2 earlier outputs/);
    assert.ok(text.indexOf('probe1') < text.indexOf('root'));
    assert.doesNotMatch(text,/queued|retry|2 of 3|Fix ready/i);
    const saved=render({panel:'menu',index:3,runs:[result]},width);
    assert.match(saved,/pair failed/);
    assert.doesNotMatch(saved,/pair_failed/);
    result.status='running';
    delete result.pair_check;
    const busy=render(state,width);
    assert.match(busy,/Comparing…[\s\S]*queued · Skip leak probes/);
    assert.doesNotMatch(busy,/suite skipped/);
  });
}
