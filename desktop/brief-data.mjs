import {createHash,randomUUID} from 'node:crypto';
import {mkdir, readdir, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {dataRoot,pythonJob,visibleText,runtime} from './job-client.mjs';

export const researchRoot=()=>join(dataRoot(),'research');
export async function researchHistory() {
  return pythonJob('s3jobs/project.py',['history','--root',researchRoot()]);
}
const pending = new Set(['queued','running']);
const blocked = new Set(['failed','unknown','invalid','incomplete']);
const metadata = ['task','source','artifact','snapshot','root','backend','error','result',
  'submitted_at','started_at','finished_at','provenance'];

// A cached detail and a fresh response must both belong to the selected attempt.
export function runIdentity(run) {
  return JSON.stringify([
    run.id, run.project, run.root, run.task, run.kind, run.backend, run.provenance, run.snapshot,
    run.sequence, run.attempt, run.submitted_at, run.started_at, run.finished_at,
    run.source, run.artifact, run.files,
  ]);
}

// Validate rows before reading acknowledgement markers or letting an entry own selection.
function readableRun(run) {
  return typeof run?.id === 'string' && run.id.length > 0 &&
    typeof run.project === 'string' && run.project.trim() !== '' &&
    (run.status === 'ready' || pending.has(run.status) || blocked.has(run.status)) &&
    (run.kind === 'sync' || ((run.kind == null || run.kind === 'check') && typeof run.task === 'string')) &&
    metadata.every(field => run[field] == null || typeof run[field] === 'string') &&
    (run.sequence == null || Number.isSafeInteger(run.sequence)) &&
    (run.attempt == null || Number.isSafeInteger(run.attempt)) &&
    (run.files == null || (Array.isArray(run.files) && run.files.every(file => typeof file === 'string')));
}

export function checkedReport(row, value) {
  // Opening a ready result can invalidate it when the runtime checks the saved bytes.
  const invalidated = row.status === 'ready' && value?.status === 'invalid';
  const identity = runIdentity(row);
  if (!readableRun(value) || runIdentity(value) !== identity ||
      (value.status !== row.status && !invalidated)) {
    value = {id:row.id, status:'unavailable', error:'This attempt’s saved evidence is unavailable.'};
  }
  return {...value, identity, listedStatus:row.status};
}

export function readSummaries(value) {
  if (!Array.isArray(value)) throw new Error('Unreadable run list');
  const counts = new Map();
  for (const run of value) counts.set(run?.id, (counts.get(run?.id) ?? 0) + 1);
  const rows = value.filter(run => readableRun(run) && counts.get(run.id) === 1);
  return {rows, skipped:rows.length !== value.length};
}

export async function runSummaries() {
  try {
    return await runtime(['runs','--metadata-only']);
  } catch (error) {
    if (!error.message.includes('unrecognized arguments: --metadata-only')) throw error;
    return runtime(['runs']);
  }
}
export async function refreshSources() {
  const path=join(researchRoot(),'snapshots',randomUUID());
  return pythonJob('s3jobs/project.py',['collect','--out',path]);
}
export async function replaySnapshot(snapshot,rule) {
  const path=join(researchRoot(),'results',randomUUID()+'.json');
  return pythonJob('s3jobs/project.py',['replay','--snapshot',snapshot.path,'--expect-snapshot',snapshot.snapshotId,
    ...rule.flatMap(v=>['--rule',v]),'--out',path]);
}
function outcomeKey(run) {
  return run.attempt == null ? run.id : JSON.stringify([run.id, run.attempt, run.status]);
}

export function returnRows(runs,seen) {
  const groups = new Map();
  for (const run of [...runs].sort((a,b)=>b.sequence-a.sequence)) {
    const k=JSON.stringify([run.project,run.task,run.kind || 'check']);
    if(!groups.has(k))groups.set(k,[]);
    groups.get(k).push(run);
  }
  const rows=[];
  for (const [taskKey, group] of groups) {
    const finished=group.filter(run=>!pending.has(run.status));
    const latest=finished[0];
    if (latest) {
      // A later successful rerun must not erase a recovery the reader missed.
      const recoveryIndex=latest.status==='ready' ? finished.findIndex((run,i)=>
        run.status==='ready' && !seen.has(outcomeKey(run)) &&
        (run.attempt>1 || blocked.has(finished[i+1]?.status))) : -1;
      const run=recoveryIndex>=0?finished[recoveryIndex]:latest;
      const previous=finished[(recoveryIndex>=0?recoveryIndex:0)+1];
      const changed=!seen.has(outcomeKey(latest)) || recoveryIndex>=0;
      const title=run.kind==='sync'?'Project sync':visibleText(run.task);
      const state=recoveryIndex>=0?'recovered':changed||blocked.has(run.status)?run.status:'latest '+run.status;
      rows.push({id:run.id,kind:'run',taskKey,run,previous,latest,state,changed,ackIds:
        // Reading the summary covers this task's older changes as well.
        finished.filter(r=>r.sequence<=latest.sequence).map(outcomeKey),
        headline:title+' · '+state});
    }
    const running=group[0];
    if (pending.has(running.status)) rows.push({id:running.id,kind:'run',taskKey,run:running,state:running.status,changed:false,
      headline:visibleText(running.task)+' · '+running.status});
  }
  return rows.sort((a,b)=>Number(blocked.has(b.run.status))-Number(blocked.has(a.run.status))
    || Number(b.changed)-Number(a.changed) || b.run.sequence-a.run.sequence);
}

function outcomeText(run, report, status) {
  if (status === 'ready') {
    if (run.kind === 'sync') return 'Project snapshot saved.';
    if (!report) return 'Opening saved run…';
    return visibleText(report.result) || 'No result text.';
  }
  const error = visibleText(report?.error || run.error);
  if (status === 'incomplete') {
    const checked = report?.checked ?? run.checked;
    const total = report?.total ?? run.total;
    if (Number.isSafeInteger(checked) && Number.isSafeInteger(total) && checked >= 0 && total >= checked) {
      return checked+' of '+total+' sources checked';
    }
  }
  if (status === 'invalid' && error.startsWith('Cannot verify accepted result:')) {
    return 'The saved result could not be verified.';
  }
  if (pending.has(status)) return 'Awaiting a completed result.';
  return error || 'Result unavailable.';
}

function executionSource(run, status) {
  if (run.provenance === 'recorded') return run.backend === 'archil' ? 'Recorded · Archil' : 'Recorded';
  if (run.backend === 'local') return 'Local';
  if (run.backend !== 'archil') return 'Saved';
  if (status === 'queued') return 'Queued · Archil';
  return status === 'running' ? 'Live · Archil' : 'Saved · Archil';
}

export function resultCard(run, report) {
  const status = report?.status ?? run.status;
  const time = run.finished_at || run.started_at || run.submitted_at;
  return {
    id:run.id, outcome:outcomeText(run, report, status), time, provenance:executionSource(run, status),
    evidence:{attempt:run.attempt, source:run.source, artifact:run.artifact, snapshot:run.snapshot},
    action:{key:'Enter', label:status === 'ready' ? 'View result' : 'View details'},
  };
}

export function selectedCard(rows, choice) {
  if (!choice) return rows[0];
  const exact = rows.find(row => row.kind === choice.kind && row.id === choice.id);
  if (choice.kind === 'app' && exact?.version !== choice.version) return;
  if (choice.kind === 'snake' && exact?.root !== choice.root) return;
  if (choice.kind !== 'run') return exact;
  const matchesTask = row => row.taskKey === choice.taskKey && row.run?.root === choice.run.root;
  if (exact) return matchesTask(exact) && exact.run.snapshot === choice.run.snapshot ? exact : undefined;
  const wasPending = pending.has(choice.run.status);
  return rows.find(row => matchesTask(row) && pending.has(row.run.status) === wasPending);
}

const seenDir=()=>join(dataRoot(),'brief-seen');
const marker=id=>createHash('sha256').update(id).digest('hex');
export async function seenIds(runs) {
  let files;
  try {files=new Set(await readdir(seenDir()));}
  catch(e){if(e.code==='ENOENT')return new Set();throw e;}
  return new Set(runs.filter(run =>
    files.has(marker(outcomeKey(run))) ||
    ((run.attempt ?? 1) <= 1 && files.has(marker(run.id)))
  ).map(outcomeKey));
}
export async function markPresented(ids) {
  if(!ids.length)return;
  await mkdir(seenDir(),{recursive:true,mode:0o700});
  await Promise.all(ids.map(async id=>{
    try{await writeFile(join(seenDir(),marker(id)),'',{flag:'wx',mode:0o600});}
    catch(e){if(e.code!=='EEXIST')throw e;}
  }));
}
