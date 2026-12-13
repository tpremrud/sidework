import stringWidth from 'string-width';
import {rowText, wrapParagraph} from './text.mjs';
import {backend} from './compare-data.mjs';

export function decision(result) {
  const policy = result.policy;
  if (!['Hold','Review','Pass'].includes(policy?.verdict) || !policy.reason)
    return {verdict:'Review',reason:'No release rule',checks:[]};
  return policy;
}

export function answer(item,room) {
  const text = item.snippet || item.actual || 'No result';
  // A source-verified tail can carry the distinguishing dimension of a long title.
  const split = text.lastIndexOf(' … ');
  if (split>0 && stringWidth(text)>room) {
    const suffix = text.slice(split+3);
    if (stringWidth(suffix)+2<=room) return '… '+suffix;
    if (/^\w+:\s*\d/.test(suffix)) return '… '+suffix;
  }
  if (item.snippet && stringWidth(text)>room && split<0) {
    const words = text.split(' ');
    while (words.length>1 && stringWidth(words.join(' '))+2>room) words.shift();
    const tail = words.join(' ');
    if (stringWidth(tail)>room/2 && stringWidth(tail)+2<=room) return '… '+tail;
  }
  return text;
}

function action(row,pin,ready) {
  if (ready) return 't  Preview for Codex';
  if (pin?.id===row.id) return 'p  Unpin this case';
  if (row.ok) return 'p  Pin this result';
  return 't  Choose a pass to protect';
}

export function verdictCard(state,ui,{ready,switchRule,pairRegression}) {
  const {result:r,job,row,protectedRow:pin,repairNotice} = state;
  const {line,clean,width,keys} = ui;
  const wide = width>=70;
  const {verdict,reason} = decision(r);
  const base = r.jobs[0];
  const revised = job.previous_lost!=null;
  const name = (revised?'Revised ':'')+job.name;
  const score = job.passed+'/'+r.count;
  const delta = job.passed-base.passed;
  const change = (delta>0?'+':'')+delta;
  const counts = job.gained+(job.gained===1?' gain':' gains')+' · '+job.lost+(job.lost===1?' loss':' losses');
  const pair = pairRegression?'Pair pass → full suite fail':r.pair_rule===r.rule?
    'Pair passed · full suite done':'Original pair · '+(r.pair_rule || 'prior rule');
  const other = r.pair_check?.rows?.length===2 && !r.pair_check.rows.some(t=>t.id===row.id);
  const priorPair = other && r.pair_rule===r.rule && !pairRegression;
  const parent = 'Parent +'+job.previous_gained+' −'+job.previous_lost+(job.previous_lost>0?' · x losses':'');
  const left = row.ok?'VIEW':'FIX';
  const right = !pin?'PIN':pin.ok?'KEEP':'CHECK';
  const closed = r.backend==='archil' && (r.parent || r.available_phases?.includes('revise')===false);
  const prompt = !row.ok && job.passed===0?'No passing case to protect':ready && closed?'t  Preview local repair':action(row,pin,ready);
  const title = verdict.toUpperCase()+'  '+reason;
  const summary = score+'  '+backend(r)+' · '+r.rule;
  const tone = verdict==='Hold'?'warn':verdict==='Pass'?'active':'title';
  const cut = (s,n)=>rowText(clean(s),n);
  if (!wide) {
    line(title,tone);
    line(summary,'muted');
    const short = revised && job.id?'Revised '+job.id.toUpperCase():name;
    const over = stringWidth(clean(short+' vs '+base.name))>width;
    const baseline = over && base.name==='Current release'?'release':base.name;
    const separator = stringWidth(clean(short+' vs '+baseline))>width?' / ':' vs ';
    const after = separator+cut(baseline,Math.floor(width/2));
    line(cut(short,width-stringWidth(after))+after,'title');
    const compactPair = revised && !pairRegression && r.pair_rule===r.rule && base.name==='Current release' ?
      'Pair passed · '+change+' vs release' : pair;
    const paired = priorPair?'Prior pair OK · '+change+(base.name==='Current release'?' vs release':' vs base'):compactPair;
    line(revised?paired:counts,pairRegression?'warn':revised?'muted':undefined);
    line(revised?parent:'',job.previous_lost?'warn':'muted');

    function block(role,item) {
      if (!item) {
        line('PIN   Choose a passing case','title');
        line('      w Find a pass','muted');
        return line('');
      }
      const prefix = role.padEnd(6);
      const text = clean(item.title || item.id);
      const slash = text.lastIndexOf('/')+1;
      const splitPath = slash && stringWidth(text)>width-6 && stringWidth(text.slice(0,slash))<=width-6;
      const [first,second] = splitPath?[text.slice(0,slash),text.slice(slash)]:wrapParagraph(text,width-6,2);
      line(prefix+first,'title');
      const room = width-8-stringWidth(item.id);
      const identity = (second && room>0?cut(second,room)+'  ':'')+item.id;
      const grade = r.policy?.kind==='search' && !item.ok && item.detail?.split(' · ')[0];
      const withGrade = identity+' · '+grade;
      line('      '+(grade && stringWidth(withGrade)<=width-6?withGrade:identity),'muted');
      line('      '+answer(item,width-6),item.ok?'active':'warn');
    }
    block(left,row);
    block(right,pin);
    line(repairNotice || prompt,'active');
    keys.push('Enter view · c swap'+(switchRule?' · r rule':''),'a History · n Loss · i Rule');
    return;
  }

  const half = Math.floor((width-3)/2);
  function two(a,b,color) {
    const first = cut(a,half);
    line(first+' '.repeat(half-stringWidth(first))+' │ '+cut(b,half),color);
  }
  const heading = cut(name,Math.floor(width/3));
  const first = cut(title,width-stringWidth(heading)-3);
  line(first+' '.repeat(width-stringWidth(first)-stringWidth(heading))+heading,tone);
  line(summary+'    '+change+' vs '+base.name,'muted');
  if (revised) line(priorPair?'Prior pair passed · '+r.pair_check.rows.map(t=>t.id).join(' + '):pair,pairRegression?'warn':'muted');
  line('');
  line('─'.repeat(width),'muted');
  line('');
  two(left+'   '+row.id,right+(pin?'   '+pin.id:''),'title');
  const titles = item=>wrapParagraph(clean(item?.title || 'Choose a passing case'),half,2);
  const a = titles(row), b = titles(pin);
  for (let i=0;i<Math.max(a.length,b.length);i++) two(a[i]||'',b[i]||'','title');
  two('','');
  two('Got   '+answer(row,half-6),pin?'Got   '+answer(pin,half-6):'w Find a passing case','title');
  const before = item=>item?.before && item.before!==item.actual?'Was   '+(item.reference || item.before):'';
  two(before(row),before(pin),'muted');
  const why = item=>item?.detail || (item?.expected?'Expected '+item.expected:'');
  two(why(row),why(pin),'muted');
  line('');
  line('─'.repeat(width),'muted');
  line('');
  line(repairNotice || prompt,'active');
  line(repairNotice?'':ready?'Two examples to review. Nothing sent.':!pin?'Pin a passing case to keep it in view.':'','muted');
  line('');
  line((base.name==='Current release'?'vs release  ':'vs baseline  ')+counts+(revised?'    '+parent:''),'muted');
  keys.push('Enter Inspect    n Loss    c Swap    i Rule    a History'+(switchRule?'    r Change rule':''));
}

// Receipts can include earlier stages. Count observations once and never sum cumulative bytes.
function recordedJobs(receipts) {
  const jobs = new Map();
  for (const {cloud} of receipts) {
    for (const [operation,entry] of Object.entries(cloud.jobs || {})) {
      const identity = [cloud.scope,operation,entry.boot || entry.started];
      jobs.set(JSON.stringify(identity),{operation,...entry});
    }
  }
  return [...jobs.values()];
}

export function trace(result,{add,line,keys}) {
  const {jobs,changed,parent,pair_check:pair,cloud,rule,count} = result;
  const history = (result.history || []).filter(step=>step.cloud);
  const receipts = cloud?[...history,{cloud}]:history;
  const archil = backend(result)==='Archil' || receipts.length>0;
  const operations = recordedJobs(receipts);
  const observed = new Set(operations.map(j=>j.operation));
  const changedJob = jobs.find(j=>j.id===changed);
  const names = list=>list.map(j=>j.name).join(', ');
  keys.push('a Return · Esc back');
  if (archil && !operations.length) {
    line('Archil history unavailable','warn');
    add('No worker evidence attached.');
    return;
  }

  line(archil?'Archil Disk · recorded':'Local run · '+rule,'title');
  add(count+' cases · '+result.name,'muted');
  if (archil) {
    const success = operations.filter(j=>j.exit===0).length;
    add(operations.length+' jobs · '+success+' exited 0',success===operations.length?'muted':'warn');
    const staged = receipts.at(-1).cloud.staged_bytes;
    const first = history[0]?.cloud?.staged_bytes;
    if (Number.isFinite(staged)) add(staged.toLocaleString('en-US')+' bytes staged');
    if (parent && observed.has('producer-revision') && history.length>1 && staged>first)
      add('+'+(staged-first).toLocaleString('en-US')+' B for revision','active');
    const initial = jobs.filter((j,i)=>observed.has('producer-'+i));
    if (initial.length) add('Ran '+names(initial));
    if (observed.has('verify')) add('Verified saved outputs');
    if (observed.has('regrade')) add('Regraded saved outputs','active');
  } else if (!parent) {
    add('Compared '+names(jobs));
  }
  if (parent && changedJob) {
    const checked = pair?.rows?.length;
    add('Revised '+changedJob.name,'title');
    if (checked) add('Checked '+checked+' cases, then '+count);
    add('Reused '+names(jobs.filter(j=>j!==changedJob)));
    if (observed.has('review')) add('Verified revised output');
  }
  if (!archil) {
    add('Saved grades · '+result.graded.join(', '));
    if (result.graded.length>1) add('Regraded saved outputs','active');
    for (const j of jobs) add(j.name+' · '+j.state,'muted');
  }
  if (archil) {
    line('');
    add('Staging counts uploaded files and markers. It excludes downloads.','muted');
    line('Recorded jobs','title');
    for (const {phase,cloud:c} of history) {
      if (phase && c.verifier) add(phase+' · '+c.verifier,'muted');
    }
    for (const j of operations) {
      add(j.operation+' · '+j.state,'title');
      if (j.boot) add('Boot · '+j.boot);
      if (j.started) add('Start · '+j.started,'muted');
      if (j.finished) add('Finish · '+j.finished,'muted');
      if (j.exit!=null) add('Exit '+j.exit,j.exit===0?'muted':'warn');
    }
  }
  add('Run · '+result.run);
  if (parent) add('Parent · '+parent);
}
