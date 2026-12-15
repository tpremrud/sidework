import {isAbsolute} from 'node:path';
import {openSessionLink} from './session-link.mjs';
import React, {useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, useInput, usePaste} from 'ink';
import {matchTask, notice} from './compare-handoff.mjs';
import {linked, repairCommand, pairArgs, savedFile, available, backend, compare, example, remember, remote, report, selection, token} from './compare-data.mjs';
import {view, remoteRevision, ruleChoices, eligible, retryable} from './compare-view.mjs';

export const compareEntry = available && {id:'compare',kind:'compare',headline:'Compare implementations',action:'Choose recipe'};
const h = React.createElement;
const accent = '#89c7b6';
const empty = {panel:'menu',runs:[],index:0};

export function Compare({active,width,height,onClose,canHandleInput,deferInput,onEditingChange}) {
  const [state,set] = useState({...empty,wait:'Reading comparisons…'});
  const [offset,scroll] = useState(0);
  const epoch = useRef(0);
  const batch = useRef();
  const {panel,index,runs,plan,result,choice,row,job,protectedRow} = state;
  const short = width < 30 || height < 14;
  const {lines,keys,selected} = view({...state,repairNotice:notice(state)},width);
  const space = Math.max(1,height-keys.length);
  const end = Math.max(0,lines.length-space);
  const start = Math.min(end,selected!=null ? Math.max(0,selected-space+1) : offset);

  function go(next) {
    epoch.current++;
    scroll(0);
    set(next);
  }
  function perform(task, wait='Verifying…', passive=false) {
    const id = ++epoch.current;
    if (!passive) {
      scroll(0);
      set({...state,wait});
    }
    const live = () => id === epoch.current;
    Promise.resolve().then(() => task(live)).then(next => {
      if (live()) set(next);
    }).catch(error => {
      if (live()) go({panel:'error',error:error.code?'Check your local library.':error.message});
    });
  }
  async function menu() {
    const {runs} = await compare('list');
    const last = selection('last');
    const at = runs.findIndex(item=>item.run===last.run);
    return {...empty,runs,index:at<0?0:at+3};
  }
  function preview(path, archil=false) {
    return perform(async () => {
      if (archil && !process.env.SIDEWORK_COMPARISON_RELEASE)
        throw Error('Archil needs an operator release. Set SIDEWORK_COMPARISON_RELEASE outside SideWork or choose Local.');
      return {panel:'plan',plan:await compare('preview',path,...archil?['--archil']:[])};
    },'Reading files…');
  }
  function assertCurrent() {
    if (choice && (selection('last').stamp!==choice.stamp || selection(choice.run).stamp!==choice.stamp))
      throw Error('Selection changed. Reopen the saved run.');
  }
  function save(input) {
    const choice = {...input,stamp:token()};
    remember(choice.run,choice);
    remember('last',{run:choice.run,stamp:choice.stamp});
    return choice;
  }
  async function load(live, input, page='card', passive=false) {
    const current = await report(input);
    const {result:r,row} = current;
    const next = {...input,run:r.run,rule:r.rule,candidate:r.selected,focus:row?.id || input.focus};
    if (!live()) return;
    if (passive) {
      assertCurrent();
      let task=state.task;
      if (state.pair && panel!=='path') {
        await validate(live);
        const fresh = r.repairs?.find(item=>item.pair===state.pair.digest);
        if (task && !fresh) throw Error('Check saved repair and reply.');
        if (fresh && fresh.phase!==task?.phase) {
          if (panel!=='saved') throw Error('Repair changed. Reopen the request.');
          task=await repairCommand('status',fresh.pair);
        }
        if (state.proposal && task?.reply!==plan.reply) throw Error('Proposal changed. Reopen the request.');
      }
      if (result.receipt && r.receipt!==result.receipt) throw Error('Receipt changed.');
      return {...state,...current,choice:next,task,wait:null};
    }
    if (choice && choice.run===r.run) assertCurrent();
    return {panel:page,choice:save(next),...current};
  }
  function select(next,pin=choice.pin,page=panel) {
    try {
      assertCurrent();
      const choiceNext = save({...choice,focus:next.id,pin});
      go({...state,panel:page,row:next,choice:choiceNext,protectedRow:result.rows.find(r=>r.id===pin)});
    } catch { go({panel:'error',error:'Selection changed. Reopen the saved run.'}); }
  }
  function changeRule() {
    const rules = ruleChoices(result);
    if (rules.length<2) return;
    const nextRule = rules[(rules.indexOf(state.nextRule || result.rule)+1)%rules.length];
    if (result.graded.includes(nextRule)) return perform(live=>load(live,{...choice,rule:nextRule}));
    go({...state,panel:'grade',nextRule});
  }
  function cardKey(input, step) {
    const rows = result.rows;
    if (input==='u' && row) {
      const tasks = result.repairs?.filter(task=>task.loss) || [];
      if (!tasks.length) return;
      const at = tasks.indexOf(matchTask(state));
      const task = tasks[(at+1)%tasks.length];
      return perform(live=>load(live,{...choice,focus:task.loss,pin:task.pin,rule:task.rule,candidate:task.candidate}));
    }
    if (input==='r' && retryable(result)) return go({...state,panel:'retry'});
    if (!row) return;
    if (input==='i') return go({...state,panel:'info'});
    if (input==='r') return changeRule();
    if (input==='c') {
      const jobs = result.jobs.slice(1);
      const candidate = jobs[(jobs.indexOf(job)+1)%jobs.length].id;
      return perform(live=>load(live,{...choice,candidate}));
    }
    if (input==='x' && job.previous_lost>0) {
      // Keep a single stable cycle across both severity groups, independent of the baseline.
      const critical = [], other = [];
      for (const item of rows) {
        if (item.previous_ok && !item.ok)
          (item.severity==='critical'?critical:other).push(item);
      }
      const losses = critical.concat(other);
      if (losses.length) select(losses[(losses.indexOf(row)+1)%losses.length]);
      return;
    }
    const pos = rows.indexOf(row);
    if (step) return select(rows[(pos+step+rows.length)%rows.length]);
    if (input==='n'||input==='w') {
      const cycle = rows.slice(pos+1).concat(rows.slice(0,pos+1));
      // Start with the highest-risk loss, then visit every loss in suite order.
      const critical = row.outcome!=='lost' && cycle.find(r=>r.outcome==='lost' && r.severity==='critical');
      const next = input==='w'?cycle.find(r=>r.ok):critical || cycle.find(r=>r.outcome==='lost') || cycle.find(r=>!r.ok);
      if (next) select(next);
    }
  }
  function check() {
    if (choice) perform(live=>load(live,choice,panel,true),'Checking evidence…', true);
  }
  useLayoutEffect(() => {
    if (!active || short) return;
    // A resized confirmation or a return from Explore always requires fresh review.
    if (panel==='menu' || panel==='path') {
      if (state.wait) perform(menu);
    } else if (panel==='plan' || panel==='changes') perform(menu);
    else if (['grade','retry','chat','revision','repair','payload','suggest'].includes(panel) ||
      (panel==='saved' && state.pair.offer && !state.task)) perform(live=>load(live,choice));
    else if (choice) perform(live=>load(live,choice,panel,true));
    return () => { epoch.current++; };
  },[active,short,width,height]);
  useLayoutEffect(() => {
    if (!active || short || state.wait || panel==='path') return;
    if (panel==='menu' && runs.some(run=>run.repairs?.includes('working'))) {
      const timer = setTimeout(()=>perform(async ()=>{
        const current = await compare('list');
        return {...state,runs:runs.map(run=>current.runs.find(value=>value.run===run.run)||run)};
      },undefined,true),1100);
      return () => clearTimeout(timer);
    }
    if (!choice) return;
    const updating = state.task?.phase==='working' || result.repairs?.some(task=>task.phase==='working');
    const timer = setTimeout(check,result.status==='running'?450:updating?900:2200);
    return () => clearTimeout(timer);
  },[state,active,short]);

  function edit(revision=false) {
    onEditingChange(true);
    go({...(revision?state:{}),panel:'path',path:''});
  }
  function submitPath() {
    if (!isAbsolute(state.path)) return go({...state,invalid:true});
    onEditingChange(false);
    if (!state.pair) return preview(state.path);
    perform(async live=>{
      await validate(live);
      const plan = await compare('revise',result.run,state.path,'--pair',state.pair.digest);
      return {...state,plan,panel:'revision'};
    },'Comparing source…');
  }
  function suggest(step) {
    const rows=result.rows;
    const cursor=rows.findIndex(item=>item.id===(state.suggested || row.id));
    for (let i=1;i<rows.length;i++) {
      const item=rows[(cursor+i*step+rows.length)%rows.length];
      if (item.ok) return go({...state,panel:'suggest',suggested:item.id});
    }
  }
  function repair() {
    perform(async live=>{
      const pair = await repairCommand('preview',...pairArgs(choice).slice(1));
      if (!live()) return;
      assertCurrent();
      if (pair.receipt!==result.receipt || pair.source_sha256!==job.sha256) throw Error('Evidence changed.');
      const stored = savedFile(pair);
      const link = stored ? await linked(pair).catch(()=>null) : null;
      return {...state,pair,stored,panel:stored?'saved':'repair',link,task:pair.task,
        proposal:false,path:null,plan:null,opened:false};
    });
  }
  function askCodex() {
    const {pair}=state;
    if (!pair.offer || state.task) return;
    perform(async live=>{
      await validate(live);
      if (!live()) return;
      const started=await repairCommand('ask',...pairArgs(choice).slice(1),'--approve',pair.offer.digest);
      if (started.pair!==pair.digest || !savedFile(pair)) throw Error('Check repair request.');
      const task=await repairCommand('status',pair.digest);
      return {...state,panel:'saved',task,stored:true,link:await linked(pair).catch(()=>null)};
    },'Starting Codex…');
  }
  function inspectFix() {
    perform(async live=>{
      await validate(live);
      const plan=await repairCommand('review',state.pair.digest);
      if (plan.reply!==state.task.reply) throw Error('Returned file changed.');
      return {...state,panel:'revision',proposal:true,plan,path:state.task.path};
    },'Verifying proposal…');
  }
  function trace() {
    if (panel==='trace') {
      go({...state,panel:state.fromTrace.panel,fromTrace:null});
      scroll(state.fromTrace.offset);
    } else go({...state,panel:'trace',fromTrace:{panel,offset}});
  }
  async function validate(live) {
    const {pair} = state;
    const fresh = await compare(...pairArgs(choice));
    if (!live() || pair.digest!==fresh.digest || pair.path!==fresh.path || pair.project!==fresh.project ||
        savedFile(pair)!==state.stored) throw Error('Repair changed. Review it again.');
    assertCurrent();
  }
  function confirmRepair() {
    perform(async live=>{
      const {pair,path} = state;
      if (panel==='chat') {
        const link = await linked(pair);
        if (JSON.stringify(link)!==JSON.stringify(state.link)) throw Error('Chat link changed.');
        await validate(live);
        if (JSON.stringify(await linked(pair))!==JSON.stringify(link)) throw Error('Chat link changed.');
        assertCurrent();
        if (!live() || !savedFile(pair)) throw Error('Check repair file.');
        await openSessionLink(link.ref,link);
        return {...state,panel:'saved',opened:true};
      }
      await validate(live);
      if (panel==='repair') {
        await compare(...pairArgs(choice),'--save',pair.digest);
        if (!savedFile(pair)) throw Error('Check repair file.');
        const link = await linked(pair).catch(()=>null);
        return {...state,panel:'saved',stored:true,link};
      }
      const {run} = state.proposal
        ? await repairCommand('run',pair.digest,'--approve',plan.digest)
        : await compare('revise',result.run,path,'--pair',pair.digest,
        '--digest',plan.digest,'--key',token());
      return load(live,{run,focus:choice.focus,pin:choice.pin});
    },panel==='revision'?backend(plan)+' · Starting revision…':'Verifying repair…');
  }
  function enter() {
    if (panel==='path') return submitPath();
    if (panel==='saved' && state.task?.phase==='ready') return inspectFix();
    if (['repair','revision','chat'].includes(panel)) return confirmRepair();
    if (panel==='menu') {
      if (index<2) return preview(example(index?'ci':'search'));
      if (index===2) return edit();
      const run = runs[index-3]?.run;
      if (run) perform(live=>load(live,{...selection(run),run}));
    } else if (panel==='card' && row) {
      perform(live=>load(live,choice,'detail'));
    } else if (panel==='grade' || panel==='retry') {
      perform(async live=>{
        assertCurrent();
        const {run} = result;
        if (panel==='retry') await compare('retry',run,'--approve',run);
        else await compare('regrade',run,'--rule='+state.nextRule,...remote(result)?['--approve',run]:[]);
        return load(live,{...choice,rule:state.nextRule || result.rule});
      },backend(result)+(panel==='grade'?' · Grading…':' · Retrying…'));
    } else if (panel==='plan') {
      perform(async live=>{
        const {run} = await compare('run',plan.path,...remote(plan)?['--archil']:[],
          '--digest',plan.digest,'--key',token());
        return load(live,{run});
      },backend(plan)+' · Starting…');
    }
  }
  function note() {
    if (!batch.current) {
      batch.current = {count:0};
      queueMicrotask(()=>{ batch.current=null; });
    }
    batch.current.count++;
    return batch.current;
  }
  function append(input) {
    if (/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(input)) return;
    set(old=>old.path.length+input.length<=4096?{...old,invalid:false,path:old.path+input}:old);
  }
  usePaste(input=>{
    note();
    if (panel==='path' && !short && !state.wait && canHandleInput()) append(input);
    deferInput();
  },{isActive:active});
  useInput((input,key)=>{
    const events = note();
    if (!canHandleInput() || key.tab || key.ctrl || key.meta || key.eventType==='release') return;
    if (panel==='path' && !state.wait && !short && !key.escape && !key.return) {
      if (key.backspace || key.delete) set(old=>({...old,path:Array.from(old.path).slice(0,-1).join('')}));
      else if (input) append(input);
      return;
    }
    deferInput();
    if (key.escape) {
      if (panel==='path') onEditingChange(false);
      if (short || panel==='menu') return onClose();
      if (panel==='trace') return trace();
      if (panel==='payload') return go({...state,panel:state.stored?'saved':'repair'});
      if (panel==='changes') return go({...state,panel:'plan'});
      if (state.pair && panel!=='saved' && panel!=='repair') return repair();
      if (choice && panel!=='card') return perform(live=>load(live,choice));
      return perform(menu);
    }
    if (short || state.wait) return;
    const step = key.upArrow || input==='k' ? -1 : key.downArrow || input==='j' ? 1 : 0;
    if (key.eventType==='repeat' && !step) return;
    if ((panel==='repair'||panel==='saved') && state.pair.offer && !state.task) {
      if (input==='o') return go({...state,panel:'payload'});
      if (input==='c' && !key.shift && !key.super && !key.hyper) {
        const id = epoch.current;
        queueMicrotask(()=>{if (events.count===1 && id===epoch.current) askCodex();});
        return;
      }
    }
    if (input==='a' && row && ['card','info','detail','trace'].includes(panel)) return trace();
    if (key.return && !key.shift && !key.super && !key.hyper) {
      const id = epoch.current;
      queueMicrotask(()=>{if (events.count===1 && id===epoch.current) enter();});
      return;
    }
    if (panel==='menu') {
      if (input==='f') return edit();
      if (input==='1'||input==='2') return preview(example(input==='1'?'search':'ci'));
      if (step) return go({...state,index:Math.min(runs.length+2,Math.max(0,index+step))});
      if (input==='r') perform(menu);
    } else if (panel==='error' && input==='r') perform(menu);
    else if (panel==='saved' && input==='v' && !remoteRevision(result)) edit(true);
    else if (panel==='saved' && input==='g' && state.link) go({...state,panel:'chat'});
    else if (panel==='suggest' && step) suggest(step);
    else if (panel==='suggest' && input==='p') select(row,state.suggested,'card');
    else if ((panel==='card'||panel==='detail') && input==='t' && row && !row.ok) {
      if (eligible(state)) repair();
      else if (job.passed>0) suggest(1);
    }
    else if (panel==='detail' && input==='w') cardKey(input,step);
    else if ((panel==='card'||panel==='detail') && input==='p' && row?.ok)
      select(row,protectedRow===row?null:row.id);
    else if (panel==='card' && (row || input==='r')) cardKey(input,step);
    else if (panel==='grade' && input==='r') changeRule();
    else if (panel==='plan' && input==='d' && plan.changes?.length) go({...state,panel:'changes'});
    else if (panel==='plan' && input==='a') preview(plan.path,!remote(plan));
    else {
      if (key.home || key.end) scroll(key.home?0:end);
      const by = key.pageUp?-space:key.pageDown?space:step;
      if (by) scroll(Math.max(0,Math.min(end,start+by)));
    }
  },{isActive:active});

  if (!active) return null;
  if (short) return h(Text,null,'Enlarge to 34×18 · Esc back');
  const text = ([value,tone],i)=>h(Text,{key:i,wrap:'truncate-end',bold:tone==='title'||tone==='active',
    dimColor:tone==='muted',color:tone==='warn'?'yellow':tone==='active'?accent:undefined},value||' ');
  return h(Box,{height,width,flexDirection:'column'},
    h(Box,{height:space,flexDirection:'column'},lines.slice(start,start+space).map(text)),
    ...keys.map((key,i)=>text([key,'active'],space+i)));
}
