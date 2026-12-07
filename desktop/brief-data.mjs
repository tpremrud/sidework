import {createHash,randomUUID} from 'node:crypto';
import {mkdir, readdir, readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {dataRoot,pythonJob,visibleText} from './job-client.mjs';

export const researchRoot=()=>join(dataRoot(),'research');
export async function researchHistory() {
  const base=researchRoot();
  async function each(kind, read) {
    let names;
    try { names=await readdir(join(base,kind)); }
    catch(err) { if(err.code==='ENOENT')return []; throw err; }
    const rows=await Promise.all(names.filter(n=>/^[0-9a-f-]{36}(\.json)?$/.test(n)).map(async n=>{
      try { return await read(join(base,kind,n)); }
      catch(err) { if(err.code==='ENOENT')return null; throw err; }
    }));
    return rows.filter(Boolean);
  }
  const snapshots=(await each('snapshots',async path=>({path,...JSON.parse(await readFile(join(path,'snapshot.json'),'utf8')).record})))
    .sort((a,b)=>b.observedAt.localeCompare(a.observedAt));
  const results=(await each('results',async path=>JSON.parse(await readFile(path,'utf8'))))
    .sort((a,b)=>b.completedAt.localeCompare(a.completedAt));
  return {snapshots,results};
}
export async function refreshSources() {
  const path=join(researchRoot(),'snapshots',randomUUID());
  return pythonJob('s3jobs/project.py',['collect','--out',path]);
}
export async function replaySnapshot(snapshot,rule) {
  const path=join(researchRoot(),'results',randomUUID()+'.json');
  return pythonJob('s3jobs/project.py',['replay','--snapshot',snapshot.path,
    ...rule.flatMap(v=>['--rule',v]),'--out',path]);
}
const pending = new Set(['queued','running']);
const blocked = new Set(['failed','unknown','invalid','incomplete']);
export function returnRows(runs,seen) {
  const groups = new Map();
  for (const run of [...runs].sort((a,b)=>b.sequence-a.sequence)) {
    const k=JSON.stringify([run.project,run.task,run.kind || 'check']);
    if(!groups.has(k))groups.set(k,[]);
    groups.get(k).push(run);
  }
  const rows=[];
  for (const group of groups.values()) {
    const finished=group.filter(run=>!pending.has(run.status));
    const latest=finished[0];
    if (latest) {
      // A later successful rerun must not erase a recovery the reader missed.
      const recoveryIndex=latest.status==='ready' ? finished.findIndex((run,i)=>
        run.status==='ready' && !seen.has(run.id) && blocked.has(finished[i+1]?.status)) : -1;
      const run=recoveryIndex>=0?finished[recoveryIndex]:latest;
      const previous=finished[(recoveryIndex>=0?recoveryIndex:0)+1];
      const changed=!seen.has(latest.id) || recoveryIndex>=0;
      const title=run.kind==='sync'?'Project sync':visibleText(run.task);
      const state=recoveryIndex>=0?'recovered':changed||blocked.has(run.status)?run.status:'latest '+run.status;
      rows.push({id:run.id,kind:'run',run,previous,latest,changed,ackIds:
        // Reading the summary covers this task's older changes as well.
        finished.filter(r=>r.sequence<=latest.sequence).map(r=>r.id),
        headline:title+' · '+state});
    }
    const running=group[0];
    if (pending.has(running.status)) rows.push({id:running.id,kind:'run',run:running,changed:false,
      headline:visibleText(running.task)+' · '+running.status});
  }
  return rows.sort((a,b)=>Number(blocked.has(b.run.status))-Number(blocked.has(a.run.status))
    || Number(b.changed)-Number(a.changed) || b.run.sequence-a.run.sequence);
}
const seenDir=()=>join(dataRoot(),'brief-seen');
const marker=id=>createHash('sha256').update(id).digest('hex');
export async function seenIds(runs) {
  let files;
  try {files=new Set(await readdir(seenDir()));}
  catch(e){if(e.code==='ENOENT')return new Set();throw e;}
  return new Set(runs.filter(r=>files.has(marker(r.id))).map(r=>r.id));
}
export async function markPresented(ids) {
  if(!ids.length)return;
  await mkdir(seenDir(),{recursive:true,mode:0o700});
  await Promise.all(ids.map(async id=>{
    try{await writeFile(join(seenDir(),marker(id)),'',{flag:'wx',mode:0o600});}
    catch(e){if(e.code!=='EEXIST')throw e;}
  }));
}
