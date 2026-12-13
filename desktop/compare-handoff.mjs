import stringWidth from 'string-width';
import {answer} from './compare-verdict.mjs';

const labels = {
  working:'Codex working',
  ready:'Fix ready',
  declined:'No change proposed',
  interrupted:'Stopped before launch',
  unknown:'Codex outcome unknown',
  failed:'No usable reply',
  unavailable:'Check repair files'
};
// Only SideWork-defined text belongs here. No provider logs or raw errors.
const stopReasons = new Map([
  ['evidence','Original files changed or could not be checked.'],
  ['profile','Codex profile check failed.'],
  ['login','Check ChatGPT sign-in in Codex.'],
  ['setup','Could not prepare the Codex job.'],
  ['command','Codex command failed. Check the CLI and model access.'],
  ['timeout','Codex timed out. Check for work still in progress.'],
  ['events','Could not verify a single Codex answer.'],
  ['output','Could not verify the reply file.'],
  ['proposal','The reply failed source or request checks.'],
  ['save','Could not save the verified answer. Check local storage.'],
]);
export const taskTitle = phase => labels[phase] || 'Check repair files';

export function matchTask({result, choice}) {
  if (!choice) return;
  return result?.repairs?.find(task=>task.receipt===result.receipt && task.candidate===choice.candidate &&
    task.rule===choice.rule && task.loss===choice.focus && task.pin===choice.pin);
}

export function notice(state) {
  const task = matchTask(state);
  if (task) return taskTitle(task.phase)+' · t '+(task.phase==='ready'?'Review':'Open');
  if (state.result?.repairs?.some(t=>t.loss)) {
    if (state.row?.ok) return 'u Find request · p '+(state.row.id===state.choice?.pin?'Unpin':'Pin');
    return 'u Find request · t Repair';
  }
}

// Code and JSON must retain whitespace, including indentation and repeated spaces.
const segments = new Intl.Segmenter();
export function literal(value, width, line, tone) {
  let part='', cells=0;
  for (const {segment} of segments.segment(value.replaceAll('\t','⇥   '))) {
    const size=stringWidth(segment);
    if (cells+size>width) {
      line(part,tone);
      part='';
      cells=0;
    }
    part+=segment;
    cells+=size;
  }
  line(part,tone);
}

export function handoff(state,{width,line,title,add,keys,clean,closed}) {
  const {panel,pair,link,task}=state;
  const saved=panel==='saved';
  const request=!task && pair.offer;
  const summary=task?.summary && 'Codex · '+task.summary;
  const summaryAfterCases=task?.phase==='ready' && width<52 && summary && stringWidth(summary)>2*width;
  if (panel==='payload') {
    title('Outgoing request · Codex');
    add('ChatGPT sign-in · uses quota');
    add(request.model+' · low effort');
    add('Fresh task, one file and two labeled cases. Review private content before sharing.','warn');
    line('');
    for (const part of request.prompt.split('\n')) literal(part,width,line);
    line('');
    if (request.profile) add('Profile · '+request.profile.path,'muted');
    add('CLI · '+request.cli.path,'muted');
    add('Preview · '+request.digest,'muted');
    keys.push('PgDn more · Esc back');
    return;
  }

  title(task?taskTitle(task.phase):state.opened?'Chat opened · nothing sent':saved?'Repair saved locally':'Prepare repair');
  if (task) {
    if (task.phase==='working') add('Return anytime. Keep Mac awake.','muted');
    else if (task.phase==='ready') add('Original project unchanged','active');
    else if (task.phase==='unknown') add('It may still be running. No automatic retry.','warn');
    else if (task.phase==='failed') {
      add(stopReasons.get(task.failure) || 'No cause recorded.','warn');
      add('No automatic retry. Use a manual revision.','muted');
    } else if (task.phase!=='declined') add('No automatic retry. Check Codex and use manual import.','warn');
    if (summary && !summaryAfterCases) add(summary);
  } else if (request) {
    line('Fresh Codex job · ChatGPT','warn');
    line('Uses quota · 2 cases + answers','warn');
    add('File · '+pair.file,'muted');
  } else {
    add(pair.unavailable || 'Local draft · nothing sent','muted');
  }
  if (!request) add(pair.file+' · '+pair.rule,'muted');
  for (const [role,item] of [['FIX',pair.loss],['KEEP',pair.pin]]) {
    const compact = width<52 && (!saved || summaryAfterCases);
    const tone=role==='FIX'?'warn':'active';
    const id=role.padEnd(5)+' '+item.id;
    const excerpt=(value,room=width-6)=>answer({snippet:clean(value)},room);
    if (compact) {
      line(id,tone);
      line(excerpt(item.title,width),'title');
    } else {
      if (!saved || !request) line('');
      line(id+'  '+clean(item.title),tone);
    }
    const prior=role==='FIX' && state.row?.reference;
    if (item.actual!=null) line('Got   '+excerpt(role==='FIX' && state.row?.snippet || item.actual),'title');
    if (prior) line('Was   '+excerpt(prior),'muted');
    else if (item.expected!=null) line('Want  '+excerpt(item.expected),'muted');
  }
  if (summaryAfterCases) add(summary);
  if (!saved) keys.push('Enter save only · Esc back');
  if (request) {
    keys.push('c Ask Codex · o View request');
    line('Nothing sent yet','muted');
  }
  if (saved) {
    if (task?.phase==='ready') keys.push('Enter review diff · Esc later');
    if (closed) keys.push('New comparison required');
    else keys.push('v Check revision · End hashes');
    if (link) keys.push('g Review linked chat');
  }
  line('');
  for (const [label,item] of [['Fix',pair.loss],['Protect',pair.pin]]) {
    add(label+' · '+item.id,'title');
    add(item.title);
    if (label==='Fix' && state.row?.reference) {
      add('Passed before · '+state.row.reference,'active');
      add('Saved label example follows. Check the title before sharing.','muted');
    }
    add('Expected · '+item.expected);
    add('Actual · '+item.actual);
    add(item.detail,'muted');
  }
  add(pair.prompt);
  add('Manual request · '+pair.path,'active');
  add('Project · '+pair.project);
  add('Source · '+pair.source_sha256);
  add('Receipt · '+pair.receipt);
  add('Request · '+pair.digest);
  if (task?.reply) add('Reply · '+task.reply);
}
