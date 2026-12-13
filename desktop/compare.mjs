import React, {useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, useInput, usePaste} from 'ink';
import {available, backend, compare, example, remember, remote, report, selection, token} from './compare-data.mjs';
import {view, eligible, retryable} from './compare-view.mjs';

export const compareEntry = available && {id:'compare',kind:'compare',headline:'Compare implementations',action:'Choose recipe'};
const h = React.createElement;
const accent = '#89c7b6';
const empty = {panel:'menu',runs:[],index:0};
const keyFor = run => run && /^[a-f0-9]{32}$/.test(run) ? run : 'last';

export function Compare({active,width,height,onClose,canHandleInput,deferInput,onEditingChange}) {
  const [state,set] = useState({...empty,wait:'Reading comparisons…'});
  const [offset,scroll] = useState(0);
  const epoch = useRef(0);
  const batch = useRef();
  const {panel,index,runs,plan,result,choice,row,job,protectedRow} = state;
  const short = width < 30 || height < 14;
  const {lines,keys,selected} = view(state,width);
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
      if (result.receipt && r.receipt!==result.receipt) throw Error('Receipt changed.');
      return {...state,...current,choice:next,wait:null};
    }
    return {panel:page,choice:save(next),...current};
  }
  function select(next,pin=choice.pin) {
    try {
      assertCurrent();
      const choiceNext = save({...choice,focus:next.id,pin});
      go({...state,row:next,choice:choiceNext,protectedRow:result.rows.find(r=>r.id===pin)});
    } catch { go({panel:'error',error:'Selection changed. Reopen the saved run.'}); }
  }
  function changeRule() {
    const rules = result.rules;
    const nextRule = rules[(rules.indexOf(state.nextRule || result.rule)+1)%rules.length];
    if (result.graded.includes(nextRule)) return perform(live=>load(live,{...choice,rule:nextRule}));
    go({...state,panel:'grade',nextRule});
  }
  function cardKey(input, step) {
    const rows = result.rows;
    if (input==='r' && retryable(result)) return go({...state,panel:'retry'});
    if (!row) return;
    if (input==='i') return go({...state,panel:'info'});
    if (input==='r') return changeRule();
    if (input==='c') {
      const jobs = result.jobs.slice(1);
      const candidate = jobs[(jobs.indexOf(job)+1)%jobs.length].id;
      return perform(live=>load(live,{...choice,candidate}));
    }
    const pos = rows.indexOf(row);
    if (step) return select(rows[(pos+step+rows.length)%rows.length]);
    if (input==='n'||input==='w') {
      const cycle = rows.slice(pos+1).concat(rows.slice(0,pos+1));
      const next = input==='w'?cycle.find(r=>r.ok):cycle.find(r=>r.outcome==='lost') || cycle.find(r=>!r.ok);
      if (next) select(next);
    }
  }
  function check() {
    if (choice) perform(live=>load(live,choice,panel,true),'Checking evidence…', true);
  }
  useLayoutEffect(() => {
    if (!active || short) return;
    if (panel==='menu' || panel==='plan') perform(menu);
    else if (choice) perform(live=>load(live,choice,panel,true));
    return () => { epoch.current++; };
  },[active,short]);
  useLayoutEffect(() => {
    if (!active || short || state.wait || !choice) return;
    const timer = setTimeout(check,result.status==='running'?450:2200);
    return () => clearTimeout(timer);
  },[state,active,short]);

  function enter() {
    if (panel==='menu') {
      if (index<2) return preview(example(index?'ci':'search'));
      const run = runs[index-3]?.run;
      if (run) perform(live=>load(live,{...selection(keyFor(run)),run}));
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
  usePaste(()=>{note(); deferInput();},{isActive:active});
  useInput((input,key)=>{
    const events = note();
    if (!canHandleInput() || key.tab || key.ctrl || key.meta || key.eventType==='release') return;
    deferInput();
    if (key.escape) {
      if (short || panel==='menu') return onClose();
      if (choice && panel!=='card') return perform(live=>load(live,choice));
      return perform(menu);
    }
    if (short || state.wait) return;
    const step = key.upArrow || input==='k' ? -1 : key.downArrow || input==='j' ? 1 : 0;
    if (key.eventType==='repeat' && !step) return;
    if (key.return && !key.shift && !key.super && !key.hyper) {
      const id = epoch.current;
      queueMicrotask(()=>{if (events.count===1 && id===epoch.current) enter();});
      return;
    }
    if (panel==='menu') {
      if (input==='1'||input==='2') return preview(example(input==='1'?'search':'ci'));
      if (step) return go({...state,index:Math.min(runs.length+2,Math.max(0,index+step))});
      if (input==='r') perform(menu);
    } else if (panel==='error' && input==='r') perform(menu);
    else if ((panel==='card'||panel==='detail') && input==='p' && row?.ok)
      select(row,protectedRow===row?null:row.id);
    else if (panel==='card' && row || panel==='card' && input==='r') cardKey(input,step);
    else if (panel==='grade' && input==='r') changeRule();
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
