import {basename} from 'node:path';
import React, {useEffect,useRef,useState} from 'react';
import {Box, Text, useInput, usePaste} from 'ink';
import {execFile} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {isAbsolute, join} from 'node:path';
import {appAction, useAppPreviews} from './prepared-previews.mjs';
import {dataRoot,hasRuntime,runtime,visibleText} from './job-client.mjs';
import {markPresented,replaySnapshot,researchHistory,returnRows,refreshSources,runSummaries,seenIds} from './brief-data.mjs';
import {bindProjectSession,getProjectSession,listProjectChats,openSessionLink,parseSessionLink} from './session-link.mjs';
import {openOriginal} from './open-original.mjs';
import {readProjectRecord} from './project-record.mjs';
import {wrapParagraph, rowText} from './text.mjs';

const h = React.createElement;
const accent = '#89c7b6';
const styles = {
  title: {bold: true},
  label: {color: accent, bold: true},
  muted: {dimColor: true},
  passage: {italic: true},
  selected: {color: 'black', backgroundColor: accent, bold: true},
};

const examples = [
  {name: 'Incomplete', summary: '1 of 2 sources checked', detail: 'The Django 6.0 release notes timed out. The refresh ended with one usable source.', hasEarlier: true},
  {name: 'Failed', summary: 'Expected a text result', detail: 'The comparison script exited successfully but returned only whitespace. This run produced no decision.', hasEarlier: true},
  {name: 'Checking', summary: 'Source refresh in progress', detail: 'The collector has read Django 5.2.8 and is waiting for the Django 6.0 release notes. The comparison is still open.'},
  {name: 'Empty', summary: 'No results yet', detail: 'This example project has its task and handoff. Its first comparison has yet to run.'},
];

function loadRecord() {
  try {
    return {record: readProjectRecord()};
  } catch (error) {
    return {error: error.message};
  }
}

function sourceLines(record) {
  const release = record.added;
  return [
    ['RECORDED SOURCE', 'label'],
    [`Django ${release.django} release notes`, 'title'],
    [`Python compatibility · snapshot ${record.observed}`, 'muted'],
    [''],
    [`“${release.passage}”`, 'passage'],
    [release.source],
    [''],
    [`Before   Python ${record.before.python} → Django ${record.before.django}`],
    [`After    Python ${record.after.python} → Django ${record.after.django}`],
    ['Dropping Python 3.11 made Django 6.0 eligible on the same saved sources.'],
    [''],
    [`Also checked · Django ${record.previous.django}`, 'title'],
    [`“${record.previous.passage}”`, 'passage'],
    [record.previous.source],
    [''],
    ['Recorded Archil stdout', 'title'],
    [record.returned],
    ['Staged inputs   compare.py and observations.json'],
    ['Snapshot SHA-256', 'muted'],
    [record.digest],
    ['Trace   spikes/archil/live-composition.json'],
    ['The verifier reopened the inputs. The decisions were returned on stdout.'],
  ];
}

function exampleLines(example, record) {
  const lines = [
    ['DESIGNED EXAMPLE', 'label'],
    [`${example.name} — ${example.summary}`, 'title'],
  ];
  if (example.name !== 'Empty') {
    const python = example.name === 'Failed' ? '3.15' : '3.12';
    lines.push([`Example run · 2026-12-07 · Python ${python}`, 'muted']);
  }
  lines.push([''], [example.detail]);
  if (example.name === 'Incomplete') {
    lines.push([''], ['Checked · Django 5.2.8', 'title'], [`“${record.previous.passage}”`, 'passage'], [record.previous.source], ['Missing · Django 6.0 release notes', 'muted']);
  }
  if (example.hasEarlier) {
    lines.push([''], ['Last complete comparison', 'title'], [`${record.observed} · Python ${record.after.python} · recorded stdout`], ['Press p to inspect the earlier result.']);
  }
  return lines;
}

function Recording({width, height, active, detail, setDetail}) {
  const [{record, error}] = useState(loadRecord);
  const [selection, setSelection] = useState(0);
  const [offset, setOffset] = useState(0);
  const [previous, setPrevious] = useState(false);
  const [notice, setNotice] = useState('');
  const columns = Math.max(1, width);
  const rows = Math.max(1, height);
  const example = examples[selection - 1];
  const inSource = !example || previous;
  const content = [];
  const add = (text, style) => {
    for (const line of wrapParagraph(text, columns)) content.push({text: line, style});
  };
  let selectedLine = 0;
  let sourceURL;
  if (error) {
    add('Project recording unavailable', 'title');
    add(error);
    add('Restore the two bundled fixtures and reopen SideWork.');
  } else if (detail) {
    const paragraphs = inSource ? sourceLines(record) : exampleLines(example, record);
    sourceURL = inSource ? record.added.source : example.name === 'Incomplete' ? record.previous.source : undefined;
    for (const [text, style] of paragraphs) add(text, style);
  } else {
    const compact = rows < 17 || columns < 49;
    add('Django compatibility', 'title');
    add('Imported project example · spikes/project-example/', 'muted');
    add(compact ? 'Task     Check Django 6 eligibility.' : 'Task      Can the team move to Django 6?');
    add(compact ? 'Handoff  Reuse the Dec 6 sources.' : 'Handoff   Reuse the December 6 sources after dropping Python 3.11.');
    if (!compact) add('');
    add('RECORDED RESULT  ·  Archil stdout', 'label');
    const titles = [`Django ${record.added.django} now qualifies`, ...examples.map(item => `${item.name} — ${item.summary}`)];
    for (const [i, title] of titles.entries()) {
      if (i === 1) add('STATE EXAMPLES', 'label');
      if (selection === i) selectedLine = content.length;
      const text = rowText(`${selection === i ? '›' : ' '} ${title}`, columns);
      content.push({text: text.padEnd(columns), style: selection === i ? 'selected' : undefined});
    }
    add('─'.repeat(Math.min(columns, 76)), 'muted');
    if (example) {
      add(`${example.name} · designed example`, 'title');
      add(example.detail);
    } else {
      add(`Before   Python ${record.before.python} → Django ${record.before.django}`);
      add(`After    Python ${record.after.python} → Django ${record.after.django}`);
      add(`Same source snapshot · ${record.observed}`, 'muted');
    }
  }

  const detailHint = sourceURL && detail ? 'o open original' : '';
  const status = detail ? (notice || detailHint) : (record ? '↵ inspect · v back' : '');
  const visibleCount = Math.max(1, rows - (status ? 1 : 0));
  const lastOffset = Math.max(0, content.length - visibleCount);
  const start = detail ? Math.min(offset, lastOffset) : Math.max(0, selectedLine - visibleCount + 1);

  useInput((input, key) => {
    if (!record || key.ctrl || key.meta || key.tab || key.eventType === 'release') return;
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    if (detail) {
      if (step) setOffset(value => Math.max(0, Math.min(lastOffset, Math.min(value, lastOffset) + step)));
      if (input === 'p' && example?.hasEarlier && !previous) {
        setPrevious(true);
        setNotice('');
        setOffset(0);
      }
      if (input === 'o' && sourceURL) {
        openOriginal(sourceURL).then(() => setNotice('Opened original in browser.'), () => setNotice('Could not open browser. Use the source URL above.'));
      }
      return;
    }
    if (step) setSelection(value => Math.max(0, Math.min(examples.length, value + step)));
    if (key.return) {
      setPrevious(false);
      setOffset(0);
      setNotice('');
      setDetail(true);
    }
  }, {isActive: active});

  if (!active) return null;
  return h(Box, {width: columns, height: rows, flexDirection: 'column', overflow: 'hidden'},
    content.slice(start, start + visibleCount).map(({text, style}, i) =>
      h(Text, {key: i, ...styles[style], wrap: 'truncate-end'}, text || ' ')),
    status ? h(Box, {marginTop: 'auto'}, h(Text, {dimColor: true, wrap: 'truncate-end'}, status)) : null,
  );
}

export function projectsHelp({width,detail,panel}) {
  if(panel==='add-app')return 'Enter add · Esc cancel';
  if(panel==='manual-chat')return 'Enter link · Esc cancel';
  if(panel==='chats')return 'Esc cancel';
  if(detail)return '↑↓ scroll · Esc back';
  return width<48?'↑↓ select · v demo':'↑↓ select · v recorded demo';
}
function date(iso) {
  if(!iso)return '';
  const time=new Date(typeof iso==='number'?iso*1000:iso);
  return Number.isNaN(time.valueOf())?'':time.toLocaleDateString(undefined,{month:'short',day:'numeric'});
}
function eligible(r) {
  return Array.isArray(r.eligible)?r.eligible.map(visibleText).join(', ') || 'none':'unknown';
}
async function snakePreview() {
  try {
    const record = JSON.parse(await readFile(join(dataRoot(), 'snake-preview.json'), 'utf8'));
    return record.project === 'Snake' && Array.isArray(record.events) ? record : null;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

export function Projects(props) {
  const {active,detail,setDetail,width,height,panel,setPanel}=props;
  const [sample,setSample]=useState(false);
  const [runs,setRuns]=useState([]);
  const [snake,setSnake]=useState(null);
  const [openingSnake,setOpeningSnake]=useState(false);
  const [liveHistory,setHistory]=useState({snapshots:[],results:[]});
  const [pinnedDetail,setPinnedDetail]=useState(null);
  const [chosen,setChosen]=useState(null);
  const [scroll,setScroll]=useState(0);
  const [notice,setNotice]=useState('');
  const [folder, setFolder] = useState('');
  const registering = useRef(false);
  const {apps, registryError, request, run: runApp, addApp} = useAppPreviews(
    active && !sample, detail ? pinnedDetail?.entry?.appId : null, setNotice,
  );
  const [busy,setBusy]=useState(false);
  const [older,setOlder]=useState(false);
  const [bound,setBound]=useState(null);
  const [chats,setChats]=useState(null);
  const [chatError,setChatError]=useState(false);
  const [manualLink,setManualLink]=useState('');
  const validManualLink=manualLink.trim().startsWith('codex://threads/') &&
    parseSessionLink(manualLink)?.provider === 'codex';
  const historyOpen=panel==='history' || panel==='list-history';
  const chatOperation=useRef(null);
  const [chatIndex,setChatIndex]=useState(0);
  const [openedRun,setOpenedRun]=useState(null);
  const [sourceIndex,setSourceIndex]=useState(0);
  const [runtimeError,setRuntimeError]=useState('');
  const seenAtEntry=useRef(null);
  const busyRef=useRef(false);
  const [seen,setSeen]=useState(new Set());
  useEffect(()=>{
    if(!active||sample)return;
    let alive=true,polling=false;
    seenAtEntry.current=null;
    async function refresh(){
      if(polling)return;
      polling=true;
      try{
        const [hist, rows, preview]=await Promise.all([researchHistory(),hasRuntime()?runSummaries():Promise.resolve([]),snakePreview()]);
        if(!Array.isArray(rows))throw new Error('Controller returned an unreadable run list.');
        const known=seenAtEntry.current ?? await seenIds(rows);
        if(!alive)return;
        seenAtEntry.current=known;
        setSeen(known);setHistory(hist);setRuns(rows);setSnake(preview);setRuntimeError('');
      }catch(e){if(alive)setRuntimeError(e.message);}
      finally{polling=false;}
    }
    refresh();const timer=setInterval(refresh,3500);
    return ()=>{alive=false;clearInterval(timer);};
  },[active,sample]);
  const live=returnRows(runs,seen);
  const latest=liveHistory.results[0],snapshot=liveHistory.snapshots[0];
  const liveResearch=snapshot && (!latest || snapshot.observedAt>latest.completedAt)?snapshot:latest;
  const researchRow={id:'research',kind:'research',headline:liveResearch?
    (liveResearch.status==='ready'?(liveResearch.runId?'Django eligibility · '+eligible(liveResearch):'Django sources collected'):
      'Django · '+liveResearch.status+' · '+liveResearch.checked+' of '+liveResearch.total+' sources checked'):'Django release check · collect sources'};
  const previews = snake ? [{id:'snake-preview',kind:'snake',headline:'Snake game · '+snake.status}] : [];
  const appRows = apps.map(app => ({
    id: 'app-' + app.id, appId: app.id, kind: 'app', headline: app.name + ' · ' + ({stopped:'Stopped', starting:'Starting', running:'Running',
      error:'Unavailable', ready:'Ready'}[app.status] || 'Checking'),
  }));
  const rows=[...appRows,...previews,...live,researchRow,{id:'example',kind:'example',headline:'Recorded Django walkthrough'}];
  const selected=rows.find(r=>r.id===chosen) || rows[0];
  const openDetail=detail ? pinnedDetail : null;
  const current=openDetail?.entry || selected;
  const history=openDetail?.history || liveHistory;
  const newestResearch=openDetail ? openDetail.research : liveResearch;
  const index=rows.indexOf(selected);
  const row=current?.run;
  const isSnake = current.kind === 'snake';
  const isApp = current.kind === 'app';
  const app = isApp ? apps.find(item => item.id === current.appId) : null;
  const currentProject = isApp ? current.id : isSnake ? snake?.project : row?.project;
  const projectRoot = isApp ? app?.root : isSnake ? snake?.root : row?.root;
  const canLink = current.kind === 'run' || isSnake || isApp;
  useEffect(()=>{
    if (!active || !openingSnake || !snake?.url) return;
    setOpeningSnake(false);
    openSnake(snake.url);
  },[active,openingSnake,snake?.url]);

  function openSnake(address) {
    try {
      const preview = new URL(address);
      if (preview.protocol !== 'http:' || preview.hostname !== '127.0.0.1') {
        throw new Error('Expected a private preview on this Mac.');
      }
      openOriginal(preview.href).then(()=>setNotice('Opened private Snake preview.'),e=>setNotice(e.message));
    } catch (error) {
      setNotice(error.message);
    }
  }

  function playSnake() {
    if (snake?.url) return openSnake(snake.url);
    if (openingSnake) return;
    if (!process.env.SNAKE_PREVIEW_LAUNCHER) {
      setNotice('Start the private preview with the Snake launcher.');
      return;
    }
    setOpeningSnake(true);
    setNotice('Starting the private preview…');
    execFile(process.env.SNAKE_PREVIEW_LAUNCHER, ['play'], {timeout:340_000}, error=>{
      setOpeningSnake(false);
      if (error) setNotice('Could not open Snake. See run history.');
    });
  }

  const previewCheck = row?.status === 'ready' && (row.kind || 'check') === 'check';
  const report = openedRun?.id === row?.id && openedRun?.listedAttempt === row?.attempt &&
    openedRun?.listedStatus === row?.status ? openedRun : null;
  useEffect(()=>{
    if (!active || sample || !row || (!detail && !previewCheck)) return;
    let alive=true;
    function present(value) {
      if (!alive) {
        return;
      }
      if (value.attempt != null && row.attempt != null && value.attempt !== row.attempt) {
        value={id:row.id,status:'unavailable',error:'This attempt’s saved evidence is unavailable.'};
      }
      setOpenedRun({...value, listedAttempt:row.attempt, listedStatus:row.status});
    }
    runtime(['show',row.id]).then(present)
      .catch(error=>present({id:row.id,status:'unavailable',error:error.message}));
    return ()=>{alive=false;};
  },[active,sample,detail,previewCheck,row?.id,row?.attempt,row?.status]);

  useEffect(()=>{
    let alive=true;
    setBound(null);
    if(active&&detail&&currentProject)getProjectSession(currentProject).then(b=>{if(alive)setBound(b);})
      .catch(e=>{if(alive)setNotice(e.message);});
    return ()=>{alive=false;};
  },[active,detail,currentProject]);
  useEffect(() => {
    if (!active || panel !== 'chats' || !projectRoot) return;
    let alive = true;
    setChats(null);
    setChatError(false);
    setChatIndex(0);
    listProjectChats(projectRoot).then(found => {
      if (alive) setChats(found);
    }, () => {
      if (!alive) return;
      setChatError(true);
    });
    return () => {alive = false;};
  },[active,panel,projectRoot]);
  const [confirm,setConfirm]=useState(null);

  async function act(action) {
    if(busyRef.current)return;
    busyRef.current=true;setBusy(true);
    setConfirm(null);setNotice(action.kind==='collect'?'Checking two publisher sources…':'Replaying the saved evidence…');
    try{
      const result=action.kind==='collect'?await refreshSources():await replaySnapshot(action.snapshot,action.rule);
      setHistory(await researchHistory());setChosen('research');
      setNotice(action.kind==='collect'?result.checked+' of '+result.total+' sources checked':
        'Replayed · '+result.sourceCalls+' new source calls');
    }catch(e){setNotice(e.message);}
    finally{busyRef.current=false;setBusy(false);}
  }
  const previousFull=newestResearch?.status!=='ready' && history.results.find(r=>r.status==='ready' &&
    (!newestResearch?.rule || JSON.stringify(r.rule)===JSON.stringify(newestResearch.rule)));
  const result=older&&previousFull?previousFull:newestResearch;
  const pinned=history.snapshots.find(item=>item.snapshotId===result?.snapshotId);
  const verifiedSources=result?.sources?.filter(s=>s.verified) || [];
  const selectedSource=verifiedSources[Math.min(sourceIndex,verifiedSources.length-1)];
  function prepare(action) {
    if(current.kind!=='research') {
      setNotice('Select Django release check to collect or replay its sources.');
      return;
    }
    if(action==='collect') { setConfirm({kind:'collect'}); return; }
    if(!pinned) {
      setNotice(result?'The original snapshot is unavailable. Collect fresh sources with c.':'Collect source passages with c first.');
      return;
    }
    const rule=result?.rule?.length===2?['3.12']:['3.11','3.12'];
    setConfirm({kind:'replay',snapshot:pinned,originalRule:result?.rule,rule});
  }
  function appendFolder(text) {
    setFolder(value => (value + text.replace(/[\x00-\x1f\x7f]/g, '')).slice(0, 4096));
  }

  async function registerFolder() {
    if (registering.current) return;
    const value = folder.trim();
    const path = value.startsWith('~/') ? join(homedir(), value.slice(2)) : value;
    if (!isAbsolute(path)) {
      setNotice('Enter the full path to the project folder.');
      return;
    }
    registering.current = true;
    try {
      const prepared = await addApp(path);
      setChosen('app-' + prepared.id);
      setPanel(null);
      setNotice(prepared.name + ' added. Press Enter to open.');
    } catch (error) {
      setNotice(error.code === 'ENOENT' ? 'Could not find the folder, manifest or a listed file.' : error.message);
    } finally {
      registering.current = false;
    }
  }

  usePaste(appendFolder, {isActive: active && panel === 'add-app'});
  usePaste(text => setManualLink(value => (value + text).slice(0,200)),
    {isActive: active && panel === 'manual-chat'});
  function openSelected(nextPanel = null) {
    setPinnedDetail({entry:current,history:liveHistory,research:liveResearch});
    setChosen(current.id);
    setScroll(0);
    setSourceIndex(0);
    setOlder(false);
    setOpenedRun(null);
    setNotice('');
    setPanel(nextPanel);
    setDetail(true);
  }
  function linkChat(link, label) {
    if (chatOperation.current) return;
    const operation = {};
    chatOperation.current=operation;
    bindProjectSession(currentProject,projectRoot,link,label)
      .then(() => getProjectSession(currentProject))
      .then(binding => {
        if (chatOperation.current !== operation) return;
        setBound(binding);
        setPanel(null);
        setScroll(0);
        setNotice(label ? 'Linked '+label+'.' : 'Codex chat linked.');
      }, () => {
        if (chatOperation.current === operation) setNotice('Could not save the link. Try again.');
      }).finally(() => {
        if (chatOperation.current === operation) chatOperation.current=null;
      });
  }
  useInput((input,key)=>{
    if (active && panel === 'add-app') {
      if (key.eventType === 'release' || key.escape || key.tab || key.meta) return;
      if (key.return) registerFolder();
      else if (key.backspace || key.delete) setFolder(value => value.slice(0, -1));
      else if (key.ctrl && input === 'u') setFolder('');
      else if (!key.ctrl && input) appendFolder(input);
      return;
    }
    if(key.eventType==='release'||key.ctrl||key.meta)return;
    if(key.escape || key.tab){
      chatOperation.current=null;
      if(key.escape) {
        setConfirm(null);
        if(panel)setScroll(0);else setOlder(false);
        setNotice('');
      }
      return;
    }
    if (panel === 'manual-chat') {
      if (key.return) {
        if (validManualLink) linkChat(manualLink.trim());
        else setNotice('Paste a Codex chat link.');
      } else if (key.backspace || key.delete) {
        setManualLink(value => value.slice(0,-1));
      } else if (input) {
        setManualLink(value => (value + input).slice(0,200));
      }
      return;
    }
    if(sample){if(input==='v'&&!detail)setSample(false);return;}
    if(confirm){
      if(key.return)act(confirm);else if(input==='n')setConfirm(null);
      return;
    }
    if(!active)return;
    const step=key.downArrow||input==='j'?1:key.upArrow||input==='k'?-1:0;
    if(detail){
      if (panel === 'chats') {
        if (step && chats?.length) {
          setChatIndex(i => Math.max(0,Math.min(chats.length-1,i+step)));
        }
        if (input==='m') {
          setNotice('');
          setManualLink('');
          setPanel('manual-chat');
        }
        if (key.return && chats?.[chatIndex]) {
          const chat = chats[chatIndex];
          linkChat('codex '+chat.id,chat.label);
        }
        return;
      }
      if(step)setScroll(s=>Math.max(0,Math.min(last,s+step)));
      if(input==='l' && canLink) {
        setNotice('');
        if (panel==='list-history') setDetail(false);
        setPanel(historyOpen ? null : 'history');
        setScroll(0);
      }
      if (!panel && isApp && app) {
        if (key.return) runApp('open', app);
        if (input === 's' && ['running','error'].includes(app.status)) runApp('stop', app);
      }
      if(input==='p'&&isSnake) playSnake();
      if(input==='p'&&current.kind==='research'&&previousFull){setOlder(!older);setScroll(0);setSourceIndex(0);}
      if(current.kind==='research'&&verifiedSources.length>1&&(input==='['||input===']')){
        const increment=input===']'?1:-1;
        setSourceIndex((sourceIndex+increment+verifiedSources.length)%verifiedSources.length);
      }
      if(current.kind==='research'&&input==='r'&&!busy)prepare('replay');
      if(input==='o'&&current.kind==='research'&&selectedSource)openOriginal(selectedSource.source).then(()=>setNotice('Opened publisher.'),e=>setNotice(e.message));
      if(input==='g'&&bound)openSessionLink(bound.ref,{cwd:bound.cwd}).then(()=>setNotice('Opened linked chat.'),e=>setNotice(e.message));
      else if (input==='g' && canLink && projectRoot && !panel) {
        setNotice('');
        setPanel('chats');
      }
      return;
    }
    if (input === 'a') {
      setFolder('');
      setNotice('');
      setPanel('add-app');
      return;
    }
    if (step) {
      setNotice('');
      setChosen(rows[Math.max(0,Math.min(rows.length-1,index+step))].id);
    } else if (input==='v'||(key.return&&current.kind==='example')) {
      setSample(true);
      setNotice('');
    } else if (input==='l' && canLink) {
      openSelected('list-history');
    } else if(key.return){
      openSelected();
      if (isApp && app) runApp('open', app);
    }
    else if(!busy&&(input==='c'||input==='r'))prepare(input==='c'?'collect':'replay');
  },{isActive:active});
  const lines=[];let selectedLine=0;
  const add=(v,kind)=>{for(const text of wrapParagraph(visibleText(v),Math.max(1,width)))lines.push({text,kind});};
  if (panel === 'add-app') {
    add('Add a prepared app', 'title');
    add('Enter the project folder containing sidework-app.json.');
    add('Opening this app runs its declared command and uploads its listed files to your Archil sandbox.', 'muted');
    add('Folder', 'label');
    add(folder || '/path/to/project');
  }else if(detail && panel==='manual-chat'){
    add('Link a Codex chat','title');
    add('Paste its Codex chat link.');
    add(validManualLink ? 'Codex link ready.' : manualLink ? 'Check the Codex link.' : 'Waiting for a link…','muted');
  }else if(detail && panel==='chats'){
    add('Link an existing Codex chat','title');
    add('Folder · '+basename(projectRoot || ''),'muted');
    if (chatError) add('Could not list local Codex chats.');
    else if (!chats) add('Looking for chats in this folder…');
    else if (!chats.length) add('No Codex chats found in this folder.');
    else if (chats.length === 1) add('One matching chat','label');
    else add(chats.length+' matching chats','label');
    for (const [i,chat] of (chats || []).entries()) {
      if (i === chatIndex) selectedLine=lines.length;
      lines.push({text:rowText((i===chatIndex?'› ':'  ')+visibleText(chat.label),width),
        kind:i===chatIndex?'selected':undefined});
    }
  }else if(detail && isApp){
    add(app?.name || 'App unavailable', 'title');
    if (historyOpen) {
      add('Run history', 'label');
      if (!app?.events.length) add('No sandbox events recorded yet.');
      for (const event of app?.events || []) {
        add(event.phase + ' · ' + new Date(event.time).toLocaleTimeString(), 'label');
        if (event.detail) add(event.detail);
      }
    } else if (app) {
      const status = {ready: 'Ready to open', starting: 'Starting sandbox…', running: 'Private preview running',
        stopped: 'Sandbox stopped', error: 'Preview unavailable'};
      add(status[app.status] || 'Checking sandbox…', 'label');
      const lastEvent = app.events.at(-1);
      if (lastEvent && ['stopped','error'].includes(app.status)) {
        add(lastEvent.detail || lastEvent.phase);
      }
    }
  }else if(detail&&isSnake){
    add('Snake game','title');
    add(snake?.status || 'Preparing the preview','label');
    if (historyOpen) {
      add('Run history','title');
      for (const event of snake?.events || []) {
        add(event.phase+' · '+new Date(event.time).toLocaleTimeString(),'label');
        add(event.detail);
      }
    } else {
      add(snake?.url ? 'The private preview is ready.' : 'Resume the saved game in a private preview.');
      add(snake?.events.findLast(event=>event.phase==='Play continued')?.detail || '');
    }
  }else if(detail&&current.kind==='run'){
    add(report && report.status!==row.status?row.task+' · '+report.status:current.headline,'title');
    const completedSync = report?.status === 'ready' && row.kind === 'sync';
    const outcome = completedSync ? 'Project snapshot saved.' : 'Awaiting a completed result.';
    add(report?(report.error||report.result||outcome):'Opening saved run…');
    add(row.project+' · '+date(row.finished_at||row.started_at||row.submitted_at),'muted');
    if (historyOpen) {
      add('Run history','label');
      if (report && !report.events?.length) add('No attempt events recorded.','muted');
      let attempt;
      const phases = {'running':'Started', 'worker-start':'Check started', 'ready':'Completed',
        'failed':'Failed', 'unknown':'Outcome unknown', 'invalid':'Evidence invalid'};
      for (const event of report?.events || []) {
        if (event.attempt !== attempt) {
          attempt = event.attempt;
          add('Attempt '+attempt,'title');
        }
        const phase = phases[event.phase] || event.phase;
        const time = event.at ? new Date(event.at).toLocaleString() : '';
        add([phase,time].filter(Boolean).join(' · '));
        if (event.detail && event.phase !== 'worker-start') add(event.detail,'muted');
      }
      add('Run '+row.id,'muted');
      if(row.source)add('Source '+row.source,'muted');
      if(row.artifact)add('Result '+row.artifact,'muted');
      add('Snapshot '+row.snapshot,'muted');
    } else {
      const files = report?.files || row.files || [];
      if (files.length) {
        add(row.kind === 'sync' ? 'Selected files' : 'Files checked','label');
        for (const file of files) add(file);
      }
    }
  }else if(detail){
    add('Django release check','title');
    if(!result)add('Collect the dated release notes with c from the daily brief. Then replay the saved bytes using r.');
    else {
      add((older?'Previous complete result':'Current evidence')+' · '+result.status+' · '+date(result.completedAt||result.observedAt),'label');
      add(result.checked+' of '+result.total+' sources checked');
      if(result.rule){
        add('Required Python '+result.rule.join(' + '));add('Eligible releases: '+eligible(result));
        if(result.verification==='receipt')add('Replay · '+result.sourceCalls+' new source calls','muted');
        const prior=history.results.find(run=>run.snapshotId===result.snapshotId && run.completedAt<result.completedAt &&
          run.rule.join(' + ')!==result.rule.join(' + '));
        if(prior)add('Earlier on these sources: Python '+prior.rule.join(' + ')+' → Django '+eligible(prior),'muted');
      }
      add('Sources observed '+date(result.observedAt),'muted');
      add('Snapshot '+result.snapshotId,'muted');if(result.runId)add('Run '+result.runId,'muted');
      if(result.verification==='recomputed')add('Older result · decision checked from saved inputs; original execution receipt unavailable.','muted');
      for(const s of result.sources||[]){add((s===selectedSource?'› ':'')+'Django '+s.django,'title');add(s.passage||s.error||'Source unavailable');add(s.source,'muted');}
      if(selectedSource)add((verifiedSources.length>1?'[ / ] select source · ':'')+'o Open Django '+selectedSource.django,'label');
      if(previousFull)add('p '+(older?'current evidence':'previous complete result'),'label');
    }
  }else{
    add('Daily project brief','title');
    const activeCount=live.filter(r=>r.changed).length;
    if (live.length) {
      add(activeCount?activeCount+' new project '+(activeCount===1?'result':'results'):'Up to date','muted');
    } else if (!newestResearch) {
      add('No project checks yet.','muted');
    }
    for(const entry of rows){
      const selected = entry === current;
      const partial = entry.kind === 'research' && newestResearch?.status === 'incomplete';
      let headline = entry.headline;
      if (partial) {
        headline = 'Django · Incomplete' + (selected ? '' : ' · '+newestResearch.checked+'/'+newestResearch.total);
      }
      if (selected && previewCheck) {
        const task = visibleText(row.task);
        if (report && report.status !== row.status) {
          headline = task+' · '+report.status;
        } else if (headline === task+' · ready' && headline.length + 2 > width) {
          headline = task;
        }
      }
      lines.push({text:rowText((selected?'› ':'  ')+(entry.changed&&!selected?'• ':'')+headline,width),kind:selected?'selected':undefined,ackIds:entry.changed?entry.ackIds:[]});
      if (selected) {
        if (partial) {
          add(newestResearch.checked+' of '+newestResearch.total+' sources checked');
        }
        if (previewCheck) {
          const finding = visibleText(report?.error || report?.result || (report ? 'No result text.' : 'Opening saved run…'));
          const preview = wrapParagraph(finding.slice(0, width * 2 + 1), width);
          lines.push({text:preview[0]});
          if (preview.length > 1) {
            const more = preview.length > 2 || finding.length > width * 2 + 1;
            lines.push({text:more ? preview[1].slice(0, width - 1).trimEnd()+'…' : preview[1]});
          }
        }
        selectedLine = lines.length - 1;
      }
      if(entry.run)add(visibleText(entry.run.project)+' · '+date(entry.run.finished_at||entry.run.submitted_at),'muted');
    }
    if(runtimeError)add(runtimeError,'muted');
    if(registryError)add(registryError,'muted');
  }
  if(history.issues?.length && (!detail || current.kind==='research')){
    add('Integrity check · '+history.issues.length+' unavailable evidence record'+(history.issues.length===1?'':'s'),'label');
    if(detail)for(const issue of history.issues)add(issue.kind+'/'+issue.name+' · '+issue.error,'muted');
  }
  const feedback=[];
  if (panel === 'add-app') {
    if (notice) feedback.push(notice);
    feedback.push('Enter trust and add · Esc cancel');
  }else if(confirm){
    if(confirm.kind==='collect')feedback.push('Collect two Django sources?');
    else {
      feedback.push('Saved '+date(confirm.snapshot.observedAt)+' · '+confirm.snapshot.snapshotId.slice(0,8));
      feedback.push(confirm.originalRule?'Original Python '+confirm.originalRule.join(' + '):'Original rule: none run yet');
      feedback.push('Replay Python '+confirm.rule.join(' + '));
    }
    feedback.push('Enter run · n cancel');
  }else{
    if(notice && !historyOpen)feedback.push(notice);
    if (!detail && !sample) {
      const action = isApp && app ? appAction(app.status) : current.kind === 'example' ? 'Open demo' : 'View result';
      feedback.push('Enter '+action);
      if (canLink) feedback.push('l run history');
      feedback.push('a add app');
    }
    if(detail && canLink && !panel) {
      if (isApp && app && request?.id !== app.id) {
        feedback.push('Enter ' + appAction(app.status));
        if (['running','error'].includes(app.status)) feedback.push('s Stop app');
      }
      feedback.push('l run history');
      if(bound) {
        feedback.push('g open linked '+bound.ref.provider+' chat');
        if(bound.label) feedback.push(bound.label);
      }
      else if (projectRoot) feedback.push('g link a Codex chat');
      if(isSnake) feedback.push('p play Snake');
    }
    if(panel==='chats') {
      if (chats?.length > 1) feedback.push('↑↓ select a chat');
      if(chats?.length) feedback.push('Enter link selected chat');
      feedback.push('m paste a chat link');
    }
    if(current.kind==='research'&&!busy){
      const actions=[];
      if(!detail)actions.push(width<48?'c collect':'c collect sources');
      if(pinned)actions.push(width<48?'r rerun rule':'r rerun on saved sources');
      if(actions.length)feedback.push(actions.join(' · '));
    }
  }
  const footer=feedback.flatMap(text=>wrapParagraph(visibleText(text),width)).slice(-height);
  const space=height-footer.length;
  const last=Math.max(0,lines.length-space);
  const start=detail&&panel!=='chats'?Math.min(scroll,last):Math.max(0,selectedLine-space+1);
  const shown=lines.slice(start,start+space);
  const shownIds=shown.flatMap(line=>line.ackIds||[]).join('|');
  useEffect(()=>{
    if(active&&!sample&&!detail&&shownIds)markPresented(shownIds.split('|')).catch(e=>setNotice(e.message));
  },[active,sample,detail,shownIds]);
  if(sample)return h(Recording,{...props});
  if(!active)return null;
  return h(Box,{width,height,flexDirection:'column',overflow:'hidden'},
    shown.map(({text,kind},i)=>h(Text,{key:i,...styles[kind],wrap:'truncate-end'},text||' ')),
    footer.length?h(Box,{marginTop:'auto',flexDirection:'column'},footer.map((text,i)=>
      h(Text,{key:i,color:accent,wrap:'truncate-end'},text))):null);
}
