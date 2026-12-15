import {handoff, literal, taskTitle} from './compare-handoff.mjs';
import {decision, trace, verdictCard} from './compare-verdict.mjs';
import {backend, remote} from './compare-data.mjs';
import {wrapParagraph, rowText} from './text.mjs';

export const clean = text => String(text).replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, '�');
const label = row => ({lost:'Lost', gained:'Gain', kept:'Kept', miss:'Miss'})[row.outcome];
const metrics = values => Object.entries(values).map(([name,value]) => name+' '+Number(value.toFixed(4))).join(' · ');

// One additional verifier is available on the original Archil comparison only.
export function ruleChoices(r) {
  const rules = r.rules || [];
  if (rules.length < 2 || !remote(r)) return rules;
  if (r.parent) return [];
  return r.graded.length >= 2 || r.available_phases?.includes('regrade')===false ? rules.filter(rule=>r.graded.includes(rule)) : rules;
}

export function remoteRevision(result) {
  return remote(result) && Boolean(result.parent || result.available_phases?.includes('revise')===false);
}

export function view(state, width) {
  const {panel, runs, index, plan, result:r, row, protectedRow:pin, job} = state;
  // A selector can behave differently when the other cases are present.
  const pairRegression = (panel==='card' || panel==='info') && r.parent &&
    job.id===r.changed && r.pair_rule===r.rule &&
    r.pair_check?.rows.some(test=>test.ok && r.rows.some(item=>item.id===test.id && !item.ok));
  const lines = [], keys = [];
  const line = (value, tone) => lines.push([rowText(clean(value), width),tone]);
  const add = (value, tone) => wrapParagraph(clean(value),width).forEach(text => line(text,tone));
  const title = value => line(value,'title');
  let selected;
  if (state.wait) {
    title(state.wait);
    add('Please keep this pane open.','muted');
  } else if (panel === 'error') {
    title('Comparison unavailable');
    add(state.error,'warn');
    add('No grade shown. Check saved runs before starting again.');
    keys.push('r Reload runs');
  } else if (panel === 'menu') {
    title('Compare implementations');
    line('Run trusted Python files only','muted');
    line('');
    for (const [i,name] of ['1  Search relevance','2  CI file selection','f  Own comparison.json'].entries())
      line((index === i ? '› ' : '  ')+name,index === i ? 'active' : null);
    line('');
    title(runs.length ? 'Saved runs · newest first' : 'Local examples · no account');
    if (!runs.length) add('Choose a recipe, then review files and runner before launch.');
    runs.forEach((run,i) => {
      const active = index === i+3;
      if (active) selected = lines.length+1;
      line((active?'› ':'  ')+(run.parent?'Revision · ':'')+run.name,active?'active':null);
      if (run.repairs?.length) {
        const phase = run.repairs.includes('ready')?'ready':run.repairs[0];
        line('  '+taskTitle(phase),phase==='ready'?'active':'muted');
      }
      const status=run.status==='complete'?'recorded':run.status==='pair_failed'?'pair failed':run.status;
      line('  '+backend(run)+' · '+status+' · '+run.run.slice(0,6),'muted');
    });
    keys.push(index<3?'Enter preview · r refresh':'Enter verify run · r refresh');
  } else if (panel==='path') {
    title(state.pair?'Revised .py':'Open comparison.json');
    if (state.invalid) add('Use a full path starting with /','warn');
    else add('Type or paste an absolute path.','muted');
    add('Only use reviewed code.');
    line('');
    const chunks = wrapParagraph(clean(state.path)+'▏',width);
    for (const chunk of chunks.slice(-7)) line(chunk,'active');
    keys.push('Enter review · Esc cancel');
  } else if (['repair','saved','payload'].includes(panel)) {
    handoff(state,{width,line,title,add,keys,clean,closed:remoteRevision(r)});
  } else if (panel==='chat') {
    title('Open linked chat?');
    add(state.link.ref.provider+' · '+(state.link.label || 'Saved session'),'active');
    add(state.link.ref.sessionId);
    add(state.link.cwd);
    add('Opens a Rex pane only. Send the file yourself.');
    add(state.pair.path);
    keys.push('Enter open · no paste or send');
  } else if (panel==='revision') {
    title('Check revision · '+state.pair.file);
    line(backend(plan)+' · '+r.rule+' · '+plan.count+' cases');
    line('Max '+plan.calls+' calls · $'+plan.cap_usd+(remote(plan)?' series cap':' · no upload'),'active');
    if (state.proposal) {
      add(remote(plan)?'Codex proposal · operator grant required':'Codex proposal · runs with your permissions','warn');
      add('Pair first, then full suite. No edits to your project.');
    } else add('Trusted code only. Pair first, then full suite if both pass.');
    add('Parent · '+r.run.slice(0,8)+' · '+plan.changed);
    if (remote(plan)) add('Upload revision to Archil. Keep Mac awake.');
    const source = plan.candidates.find(c=>c.id===plan.changed).sha256;
    const diff = (plan.diff || 'Only line endings changed.').split('\n');
    // Keep the generated storage name below the code. Never replace a hunk.
    if (state.proposal && diff[1]==='+++ '+source+'.py') diff[1]='+++ Proposed '+state.pair.file;
    for (const part of diff)
      literal(part,width,line,part.startsWith('+')?'active':part.startsWith('-')?'warn':null);
    add(state.path);
    add('Source · '+source);
    add('Plan · '+plan.digest);
    keys.push('Enter run · PgDn review diff');
  } else if (panel === 'changes') {
    title('Changes vs '+plan.candidates[0].file);
    for (const change of plan.changes) {
      add(change.id+' · '+change.file,'title');
      for (const part of (change.diff || 'No line changes').split('\n'))
        add(part.replaceAll('\t','⇥   '),part.startsWith('+')?'active':part.startsWith('-')?'warn':null);
    }
    keys.push('Esc plan · PgDn more');
  } else if (panel === 'plan') {
    title(plan.name);
    line(backend(plan)+' · '+plan.count+' cases · '+plan.rules[0]);
    line('Max '+plan.calls+' calls · $'+plan.cap_usd+(remote(plan)?' series cap':' · no upload'),'active');
    add('Only run trusted Python code.','warn');
    if (remote(plan) && plan.region) add('Region · '+plan.region);
    if (remote(plan)) add('Uploads code, cases, labels and grader. Keep Mac awake.');
    for (const [i,c] of plan.candidates.entries()) add((i ? c.id : 'Base')+' · '+c.name+' · '+c.file);
    add('Rules · '+plan.rules.join(', '),'muted');
    if (remote(plan)) add('Requires a separate operator grant for this plan.');
    add(plan.path);
    for (const file of plan.files) {
      add(file.file+' · '+file.bytes+' B','title');
      add(file.sha256,'muted');
    }
    add('Plan SHA-256'); add(plan.digest,'muted');
    if (plan.changes?.length) keys.push('d Review code vs baseline');
    keys.push('Enter run · a '+(remote(plan)?'Local':'Archil'));
  } else if (panel === 'card' && row) {
    verdictCard(state,{width,line,keys,clean},{
      ready:eligible(state), switchRule:ruleChoices(r).length>1, pairRegression
    });
  } else if (panel==='suggest') {
    const suggestion=r.rows.find(item=>item.id===state.suggested);
    title('Protect a passing case');
    line('');
    add('Fix · '+row.id,'warn');
    add(row.title);
    line('');
    add('Pin · '+suggestion.id,'active');
    add(suggestion.title);
    add('Got · '+(suggestion.snippet||suggestion.actual));
    line('');
    add('Pinning keeps this result beside the failure. Nothing is sent.','muted');
    keys.push('↑↓ choose · p Pin · Esc back');
  } else if (panel === 'detail') {
    title(label(row)+' · '+row.id);
    if (row.previous_ok && !row.ok) add('Parent pass → fail','warn');
    add(row.title);
    if (row.snippet && row.snippet!==row.actual_full) add(row.snippet,'active');
    const split = row.reference?row.expected.indexOf(' e.g. '):-1;
    add('Expected · '+(split>=0?row.expected.slice(0,split):row.expected));
    if (row.reference) add('Passed before · '+row.reference,'active');
    const product = row.actual_full && row.actual.split(' · ')[0];
    add('Actual · '+(product?product+' · '+row.actual_full:row.actual),'active');
    add(row.detail);
    if (split>=0) {
      add('Label example · '+row.expected.slice(split+6),'muted');
      add('A label can conflict with the title. Check the products.','muted');
    }
    if (row.previous!=null) add('Parent · '+row.previous+' · '+(row.previous_ok?'Pass':'Fail'));
    add('Baseline · '+row.before+' · '+(row.before_ok?'Pass':'Fail'));
    add(r.jobs[0].name,'muted');
    add(job.name+' · '+r.rule);
    if (pin) {
      add('Pin · '+pin.id+' · '+label(pin));
      add(pin.title);
      add(pin.actual_full || pin.actual);
    }
    keys.push('a History');
    keys.push(eligible(state)?'t Prepare repair':row.ok?(pin?.id===row.id?'p Unpin':'p Pin this pass'):job.passed?'t Choose a pass to protect':'No passing case · Esc back');
  } else if (panel === 'trace') {
    trace(r,{add,line,keys});
  } else if (panel === 'info') {
    const policy = decision(r);
    add(policy.verdict+' · '+policy.reason,policy.verdict==='Hold'?'warn':'title');
    if (policy.kind==='search' && policy.verdict!=='Review') {
      add('Critical = Exact → Irrelevant. Limit 0 vs current release.','muted');
    }
    for (const check of policy.checks || []) add((check.ok?'Pass':'Fail')+' · '+check.label,check.ok?'muted':'warn');
    title(r.name);
    add(backend(r)+' · '+r.rule+' · '+r.count+' cases','active');
    add('Saved grades · '+r.graded.join(', '));
    if (remote(r)) add(remoteRevision(r)?'Recorded · new series needed to revise.':'Rule changes on original run only · one alternate.','muted');
    if (r.parent) {
      add('Revision of '+r.parent.slice(0,8)+' · '+r.changed);
      const comparePair = pairRegression || (job.id===r.changed && r.pair_rule!==r.rule);
      if (pairRegression) add('Pair → full suite · '+r.rule,'warn');
      else add('Original · '+(r.pair_rule || 'prior rule')+(comparePair?' → '+r.rule:''),'title');
      for (const test of r.pair_check.rows) {
        const active = comparePair && r.rows.find(item=>item.id===test.id);
        add('Pair · '+test.id+' · '+(test.ok?'Pass':'Fail')+
          (active?' → '+(active.ok?'Pass':'Fail'):''),active && !active.ok?'warn':null);
      }
      if (r.previous_metrics) add('Parent · '+metrics(r.previous_metrics));
    }
    add('Base '+r.jobs[0].passed+' · '+job.critical+' critical');
    for (const [i,j] of r.jobs.entries()) {
      add((i?'':'Base · ')+j.name+' · '+j.passed+'/'+r.count, j===job?'active':'title');
      if (i) add('+'+j.gained+' −'+j.lost+' · '+j.critical+' critical');
      add(metrics(j.metrics));
    }
    if (r.cloud) {
      add('Archil · '+r.cloud.verifier,'title');
      for (const [name,j] of Object.entries(r.cloud.jobs))
        add(name+' · '+j.state+' · exit '+j.exit+' · '+String(j.boot).slice(0,10));
      add('Bytes staged · '+r.cloud.staged_bytes);
      add('Inputs · '+r.cloud.case_sha256);
      add('Scope · '+r.cloud.scope);
      for (const [name,digest] of Object.entries(r.cloud.uploads)) add(name+' · '+digest);
    }
    if (r.parent) add('Parent run · '+r.parent);
    add('Run · '+r.run);
    add('Receipt · '+r.receipt);
    add('Plan · '+r.digest);
    add('Python · '+r.python);
    add(r.path);
    for (const j of r.jobs) {
      add(j.file+' · '+j.state,'title');
      add('Source · '+j.sha256);
      add('Output · '+j.output_sha256);
    }
    keys.push('↑↓ scroll · Home / End');
    keys.push('a History');
  } else if (panel === 'grade') {
    title('Grade saved outputs');
    add(r.rule+' → '+state.nextRule,'active');
    add(backend(r)+' · 0 candidate runs');
    add(remote(r)?'1 Archil verifier · $1 series cap. Needs operator approval.':'Run trusted grader only · $0');
    add('Your earlier grade stays saved.');
    add(r.name+' · '+r.run);
    keys.push('Enter grade · r next rule');
  } else if (panel === 'retry') {
    title('Retry unfinished work?');
    add(r.name);
    add('Local · $0 · trusted code');
    add(r.run);
    keys.push('Enter retry');
  } else if (panel === 'card' && r.status==='pair_failed') {
    // The pair stopped the revision before the full run could start.
    title('Pair failed · suite skipped');
    add(backend(r)+' · '+r.name);
    const checks=r.pair_check.rows;
    for (const test of checks.filter(t=>!t.ok)) {
      add(test.id+' · Fail','warn');
      add('Got '+test.actual+' · Need '+test.expected);
    }
    for (const test of checks.filter(t=>t.ok)) add(test.id+' · Pass · '+test.actual);
    add('Full suite · 0/'+r.count+' graded');
    const kept=r.jobs.filter(j=>j.id!==r.changed && j.state==='saved').length;
    if (kept) add('Kept '+kept+' earlier output'+(kept===1?'':'s'));
    add('Revision · '+r.jobs.find(j=>j.id===r.changed).name);
    add(r.run,'muted');
    keys.push('Esc saved runs');
  } else if (panel === 'card') {
    title(r.status==='running'?'Comparing…':'Incomplete · '+r.status);
    add(backend(r)+' · '+r.name);
    if (r.status!=='running') add('Full suite · 0/'+r.count+' graded','warn');
    line(r.jobs.filter(j=>j.state==='saved').length+' of '+r.jobs.length+' outputs saved');
    for (const j of r.jobs) add(j.state+' · '+j.name);
    if (r.blocker) add(r.blocker,'warn');
    add(r.run,'muted');
    keys.push(retryable(r)?'r Review retry':'Esc saved runs');
  }
  return {lines,keys,selected};
}

export function eligible({row,protectedRow,job,result}) {
  return row && !row.ok && protectedRow?.ok && job !== result.jobs[0];
}
export function retryable(r) {
  return !remote(r) && ['interrupted','incomplete'].includes(r.status);
}
