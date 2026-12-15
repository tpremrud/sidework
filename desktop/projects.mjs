import {Compare, compareEntry} from './compare.mjs';
import {existsSync} from 'node:fs';
import {basename} from 'node:path';
import React, {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {Box, Text, useInput, usePaste} from 'ink';
import {execFile} from 'node:child_process';
import {readFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {isAbsolute, join} from 'node:path';
import {appAction, readEvents, useAppPreviews} from './prepared-previews.mjs';
import {dataRoot,hasRuntime,runtime,visibleText} from './job-client.mjs';
import {markPresented,replaySnapshot,researchHistory,returnRows,refreshSources,runSummaries,readSummaries,checkedReport,runIdentity,seenIds,selectedCard,resultCard} from './brief-data.mjs';
import {bindProjectSession,getProjectSession,listProjectChats,openSessionLink,parseSessionLink} from './session-link.mjs';
import {openOriginal} from './open-original.mjs';
import {readProjectRecord} from './project-record.mjs';
import {readRecordedResults, recordedAction, recordedDetail, readRestore, treasury} from './recorded-results.mjs';
import * as setupView from './archil-setup.mjs';
import {checkTreasury, readTreasury} from './treasury.mjs';
import stringWidth from 'string-width';
import {wrapParagraph, rowText, middleText} from './text.mjs';
import {holdForRead, navigationKey} from './input-batch.mjs';
import {SearchReview, searchEntry} from './search-review.mjs';
import {SearchChecks, checksEntry, hasChecks} from './search-checks.mjs';

const {ArchilSetup, localSetup, setupDetail, setupEntry} = setupView;
const experimentURL = new URL('./experiment.mjs', import.meta.url);
const appURL = new URL('./app-detail.mjs', import.meta.url);
const {Experiment, experimentHelp} = existsSync(experimentURL) ? await import(experimentURL) : {};
const {appDetail} = existsSync(appURL) ? await import(appURL) : {};
const experimentEntry = {id:'experiment', kind:'experiment', headline:'Run experiment', action:'Load YAML'};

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
  } catch {
    return {error: 'Could not read the saved Django source files.'};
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

function jumpOffset(key, current, last, rows) {
  if (key.home) return 0;
  if (key.end) return last;
  const direction = key.pageDown ? 1 : key.pageUp ? -1 : 0;
  if (!direction) return null;
  const distance = Math.max(1, rows - 1);
  return Math.min(last, Math.max(0, Math.min(current, last) + direction * distance));
}

function Recording({width, height, active, detail, setDetail, canHandleInput, deferInput}) {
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
  const status = detail ? (notice || detailHint) : (record ? 'Enter inspect · Esc back' : 'Esc back');
  const visibleCount = Math.max(1, rows - (status ? 1 : 0));
  const lastOffset = Math.max(0, content.length - visibleCount);
  const start = detail ? Math.min(offset, lastOffset) : Math.max(0, selectedLine - visibleCount + 1);

  useInput((input, key) => {
    if (!canHandleInput() || !record || key.ctrl || key.meta || key.tab || key.eventType === 'release') return;
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    if (detail) {
      const jump = jumpOffset(key, offset, lastOffset, visibleCount);
      if (jump !== null) {
        deferInput();
        setOffset(jump);
        return;
      }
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
    if (step || key.return) deferInput();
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

export function projectsHelp({width,detail,panel,checkHint}) {
  if (panel === 'setup') return '';
  if (panel === 'experiment') return experimentHelp({width});
  if (panel === 'compare') return 'Esc back · ↑↓ move · PgDn more';
  if (panel === 'search-checks') return checkHint ? 'Esc back · ' + checkHint : 'Esc back';
  if (panel === 'search-review') return 'Esc back · 0 model calls here';
  if(panel==='add-app')return 'Esc back';
  if(panel==='manual-chat')return 'Enter link · Esc cancel';
  if(panel==='chats')return 'Esc cancel';
  if (detail) {
    if (width < 30) return '↑↓ · Home/End · Esc back';
    return width < 53 ? '↑↓ PgUp/Dn Home/End · Esc back'
      : '↑↓ scroll · PgUp/PgDn page · Home/End jump · Esc back';
  }
  return width<29?'↑↓ · Tab · q':width<48?'↑↓ move · q quit':'↑↓ select · v Django walkthrough';
}
function date(iso) {
  if(!iso)return '';
  const time=new Date(typeof iso==='number'?iso*1000:iso);
  return Number.isNaN(time.valueOf())?'':time.toLocaleDateString(undefined,{month:'short',day:'numeric'});
}
const resultTime = new Intl.DateTimeFormat(undefined, {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit', hourCycle:'h23'});

function resultHeading(entry, report, width, selected) {
  const {run, state} = entry;
  const title = run.kind === 'sync' ? 'Project sync' : visibleText(run.task);
  const status = report && report.status !== run.status ? report.status : state;
  const label = status === 'incomplete' ? 'Incomplete' : status;
  const suffix = ' · ' + label;
  const room = width - stringWidth(suffix);
  if (selected && stringWidth(title) <= width && stringWidth(title) > room) {
    return {text:title, extra:label};
  }
  const short = middleText(title, room);
  return {text:short + suffix, fullTitle:short === title ? null : title};
}

function resultLines(card, project, width) {
  const name = visibleText(project);
  const time = typeof card.time === 'string' ? Date.parse(card.time) : NaN;
  const when = Number.isFinite(time) ? resultTime.format(time) : 'Time unknown';
  const stamp = card.provenance + ' · ' + when;
  const full = name + ' · ' + stamp;
  if (stringWidth(full) <= width) return [full];
  const projectName = stringWidth(name) <= width * 2 ? name : middleText(name, width);
  return [projectName, stamp];
}

function eligible(r) {
  return Array.isArray(r.eligible)?r.eligible.map(visibleText).join(', ') || 'none':'unknown';
}
async function snakePreview() {
  try {
    const record = JSON.parse(await readFile(join(dataRoot(), 'snake-preview.json'), 'utf8'));
    if (record?.project !== 'Snake' || typeof record.status !== 'string' ||
        typeof record.root !== 'string' || !isAbsolute(record.root) ||
        readEvents(record.events, 'time').invalidEvents) {
      throw new Error('Invalid preview');
    }
    return record;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

export function Projects(props) {
  const {active,setDetail,width,height,panel,setPanel}=props;
  const [sample,setSample]=useState(false);
  // The Django walkthrough owns the detail key while it is open.
  const detail = props.detail && !sample;
  const [runs,setRuns]=useState([]);
  const [checksVisible, setChecksVisible] = useState(hasChecks);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [recording, setRecording] = useState(null);
  const [recordedResults, setRecordedResults] = useState(readRecordedResults);
  useLayoutEffect(() => {
    if (active && !detail && !sample) setRecordedResults(readRecordedResults());
  }, [active, detail, sample]);
  const [setup, setSetup] = useState(null);
  const [snake,setSnake]=useState(null);
  const snakeLauncher = useRef(null);
  const snakeBrowser = useRef(null);
  const foregroundSnake = useRef(null);
  const [liveHistory,setHistory]=useState({snapshots:[],results:[]});
  const [pinnedDetail,setPinnedDetail]=useState(null);
  const [chosen,setChosen]=useState(null);
  const [scroll,setScroll]=useState(0);
  const [notice,setNotice]=useState('');
  const [folder, setFolder] = useState('');
  const registering = useRef(null);
  const [adding, setAdding] = useState(false);
  // The parent can close this form even while a resize has suspended Projects input.
  useLayoutEffect(() => {
    if (panel !== 'add-app' && registering.current) {
      registering.current.inForm = false;
    }
  }, [panel]);
  const {apps, registryError, registryLoaded, pendingIds, run: runApp, addApp} = useAppPreviews(
    active && !sample, detail && !panel ? pinnedDetail?.entry?.appId : null, setNotice,
  );
  const [busy,setBusy]=useState(false);
  const [older,setOlder]=useState(false);
  const [bound,setBound]=useState(null);
  const [invalidBinding, setInvalidBinding] = useState(false);
  const [chats,setChats]=useState(null);
  const [chatError,setChatError]=useState(false);
  const [manualLink,setManualLink]=useState('');
  const validManualLink=manualLink.trim().startsWith('codex://threads/') &&
    parseSessionLink(manualLink)?.provider === 'codex';
  const historyOpen=panel==='history' || panel==='list-history';
  const chatOperation=useRef(null);
  const pendingSplits = useRef(new Set());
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
    async function loadRuns() {
      const {rows, skipped} = readSummaries(hasRuntime() ? await runSummaries() : []);
      const seen = seenAtEntry.current ?? await seenIds(rows);
      return {rows, seen, skipped};
    }
    async function refresh(){
      if(polling)return;
      polling=true;
      // One bad file must not suppress unrelated work or put parser output on screen.
      const [history, runs, preview] = await Promise.allSettled([researchHistory(), loadRuns(), snakePreview()]);
      polling = false;
      if (!alive) return;
      const warnings = [];
      if (history.status === 'fulfilled') {
        setHistory(history.value);
      } else {
        warnings.push('Could not refresh research.');
      }
      if (runs.status === 'fulfilled') {
        seenAtEntry.current = runs.value.seen;
        setSeen(runs.value.seen);
        setRuns(runs.value.rows);
        if (runs.value.skipped) warnings.push('Unreadable checks skipped.');
      } else {
        setRuns([]);
        warnings.push('Could not refresh checks.');
      }
      setSnake(preview.status === 'fulfilled' ? preview.value : null);
      if (preview.status === 'rejected') warnings.push('Snake preview unavailable.');
      setRuntimeError(warnings.join(' '));
      setChecksVisible(hasChecks());
      setHistoryLoaded(true);
    }
    refresh();const timer=setInterval(refresh,3500);
    return ()=>{alive=false;clearInterval(timer);};
  },[active,sample]);
  const live=returnRows(runs,seen);
  const latest=liveHistory.results[0],snapshot=liveHistory.snapshots[0];
  const liveResearch=snapshot && (!latest || snapshot.observedAt>latest.completedAt)?snapshot:latest;
  const researchRow={id:'research',kind:'research',action:liveResearch ? 'View result' : 'View instructions',headline:liveResearch?
    (liveResearch.status==='ready'?(liveResearch.runId?'Django eligibility · '+eligible(liveResearch):'Django sources collected'):
      'Django · '+liveResearch.status+' · '+liveResearch.checked+' of '+liveResearch.total+' sources checked'):'Django · Collect sources'};
  const previews = snake ? [{id:'snake-preview',kind:'snake',root:snake.root,headline:'Snake game · '+snake.status}] : [];
  const appRows = apps.map(app => {
    const status = {stopped:'Stopped', starting:'Starting', running:'Running',
      error:'Unavailable', ready:'Ready'}[app.status] || 'Checking';
    const name = middleText(visibleText(app.name), width - stringWidth('›  · ' + status));
    return {id:'app-' + app.id, appId:app.id, version:app.version, kind:'app', headline:name + ' · ' + status};
  });
  const pending = !historyLoaded || !registryLoaded;
  const [showPartial, setShowPartial] = useState(false);
  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => setShowPartial(true), 1000);
    return () => clearTimeout(timer);
  }, [pending]);
  const loading = pending && !showPartial;
  const work = [...appRows, ...previews, ...live];
  if (liveResearch) work.push(researchRow);
  const rows = [...work, ...recordedResults,
    {id: 'example', kind: 'example', headline: 'Django · Release walkthrough'}, setupEntry];
  if (Experiment) rows.push(experimentEntry);
  if (searchEntry) rows.push(searchEntry);
  if (checksVisible) rows.push(checksEntry);
  if (compareEntry) rows.push(compareEntry);
  if (!liveResearch) rows.push(researchRow);
  const selected = selectedCard(rows, chosen) ??
    {kind:'missing', headline:'Selection unavailable'};
  if (selected.kind === 'missing') rows.unshift(selected);
  useLayoutEffect(() => {
    if (loading) return;
    if (selected.kind === 'missing') {
      if (chosen?.kind !== 'missing') setChosen(selected);
      return;
    }
    if (detail) return;
    if (chosen?.id !== selected.id || chosen?.run?.status !== selected.run?.status) {
      setChosen(selected);
    }
  }, [loading, detail, chosen, selected]);
  const openDetail=detail ? pinnedDetail : null;
  const current=openDetail?.entry || selected;
  const history=openDetail?.history || liveHistory;
  const newestResearch=openDetail ? openDetail.research : liveResearch;
  const index=rows.indexOf(selected);
  const row=current?.run;
  const isSnake = current.kind === 'snake';
  const sameSnake = isSnake && selected.kind !== 'missing' && snake && current.root === snake.root;
  const isApp = current.kind === 'app';
  const app = isApp ? apps.find(item => item.id === current.appId) : null;
  const changedRegistration = isApp && (!app || selected.kind === 'missing' || current.version !== app.version);
  const appPending = app && pendingIds.has(app.id);
  const currentProject = isApp && !changedRegistration ? current.id : sameSnake ? snake.project : row?.project;
  const projectRoot = isApp ? app?.root : sameSnake ? snake.root : row?.root;
  const canLink = current.kind === 'run' || sameSnake || isApp;
  useEffect(() => {
    const launch = snakeLauncher.current;
    if (sameSnake && launch && foregroundSnake.current === launch && snake.url) openSnake(snake.url);
  }, [sameSnake, snake?.url]);

  async function openSnake(address) {
    if (snakeBrowser.current) return;
    const request = {};
    snakeBrowser.current = foregroundSnake.current = request;
    try {
      const preview = new URL(address);
      if (preview.protocol !== 'http:' || preview.hostname !== '127.0.0.1' || !preview.port ||
          preview.username || preview.password) throw new Error();
      await openOriginal(preview.href);
      if (foregroundSnake.current === request) setNotice('Opened private Snake preview.');
    } catch {
      if (foregroundSnake.current === request) setNotice('Could not open the private preview on this Mac.');
    } finally {
      snakeBrowser.current = null;
      if (foregroundSnake.current === request) foregroundSnake.current = null;
    }
  }

  async function playSnake() {
    if (!sameSnake || snakeBrowser.current || (snakeLauncher.current && !snake.url)) return;
    const request = {};
    foregroundSnake.current = request;
    const saved = await snakePreview().catch(() => null);
    if (foregroundSnake.current !== request) return;
    if (!saved || saved.root !== current.root || saved.url !== snake.url) {
      foregroundSnake.current = null;
      setSnake(saved);
      setNotice('Preview changed. Check the current game.');
      return;
    }
    if (saved.url) return openSnake(saved.url);
    if (!process.env.SNAKE_PREVIEW_LAUNCHER) {
      foregroundSnake.current = null;
      setNotice('Start the private preview with the Snake launcher.');
      return;
    }
    snakeLauncher.current = request;
    setNotice('Starting the private preview…');
    execFile(process.env.SNAKE_PREVIEW_LAUNCHER, ['play'], {timeout:340_000}, error => {
      snakeLauncher.current = null;
      if (foregroundSnake.current !== request) return;
      foregroundSnake.current = null;
      setNotice(error ? 'Could not open Snake. See run history.' : 'Private preview closed.');
    });
  }

  const previewCheck = row?.status === 'ready' && (row.kind || 'check') === 'check';
  const identity = row && runIdentity(row);
  const report = openedRun?.identity === identity && openedRun?.listedStatus === row?.status ? openedRun : null;
  const card = row && resultCard(row, report);
  useEffect(()=>{
    if (!active || sample || !row || (!detail && !previewCheck)) return;
    let alive=true;
    function present(value) {
      if (!alive) {
        return;
      }
      const checked = checkedReport(row, value);
      setOpenedRun({...checked, ...readEvents(checked.events === undefined ? [] : checked.events, 'at')});
    }
    runtime(['show',row.id]).then(present)
      .catch(() => present(null));
    return ()=>{alive=false;};
  },[active,sample,detail,previewCheck,identity,row?.status]);

  useLayoutEffect(()=>{
    let alive=true;
    setBound(null);
    setInvalidBinding(false);
    if(active&&detail&&currentProject)getProjectSession(currentProject,projectRoot).then(b=>{if(alive)setBound(b);})
      .catch(()=>{if(alive)setInvalidBinding(true);});
    return ()=>{alive=false;};
  },[active,detail,currentProject,projectRoot]);
  // Leaving cancels presentation. The same launcher stays busy until its own reply.
  useLayoutEffect(() => () => {
    chatOperation.current = null;
    foregroundSnake.current = null;
  }, [active, detail, panel, currentProject, projectRoot]);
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
      setHistory(await researchHistory());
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
      setNotice('Select the Django project to collect or rerun sources.');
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
    if (registering.current) return;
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
    const registration = {inForm: true};
    registering.current = registration;
    setAdding(true);
    setNotice('');
    try {
      const prepared = await addApp(path);
      // Esc leaves the form. A completed import may add a row but must not redirect Enter.
      if (!registration.inForm) return;
      setChosen({kind:'app', id:'app-' + prepared.id, version:prepared.version});
      setPanel(null);
      setNotice(prepared.name + ' added. Press Enter to open.');
    } catch (error) {
      if (!registration.inForm) return;
      if (error.code === 'ENOENT') setNotice('Could not find the folder, manifest or a listed file.');
      else if (error instanceof SyntaxError) setNotice('Check the JSON in sidework-app.json.');
      else if (error.code) setNotice('Could not read or save the app files.');
      else setNotice(error.message);
    } finally {
      registering.current = null;
      setAdding(false);
    }
  }

  function openRecording(entry) {
    setPinnedDetail({entry});
    setChosen(entry);
    setRecording(entry === treasury ? readTreasury() : readRestore());
    setScroll(0);
    setNotice('');
    setDetail(true);
  }

  // Route text that arrives with the shortcut to the new field. Never submit an unseen form.
  const pendingEditor = useRef(null);
  const edited = useRef(false);
  useLayoutEffect(() => { pendingEditor.current = null; }, [active, panel]);
  function openEditor(name) {
    pendingEditor.current = name;
    setPanel(name);
  }
  function pasteText(text) {
    if (!pendingEditor.current && !props.canHandleInput()) return;
    const field = pendingEditor.current || panel;
    if (field === 'add-app' || field === 'manual-chat') holdForRead(edited);
    if (field === 'add-app') appendFolder(text);
    if (field === 'manual-chat') setManualLink(value => (value + text).slice(0,200));
  }
  usePaste(pasteText, {isActive: active && !props.delegated && !sample});
  function openSelected(nextPanel = null) {
    setPinnedDetail({entry:current,history:liveHistory,research:liveResearch});
    setChosen(current);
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
      .then(() => getProjectSession(currentProject, projectRoot))
      .then(binding => {
        if (chatOperation.current !== operation) return;
        setBound(binding);
        setInvalidBinding(false);
        setPanel(null);
        setScroll(0);
        setNotice('Codex chat linked.');
      }, () => {
        if (chatOperation.current === operation) setNotice('Could not save the link. Try again.');
      }).finally(() => {
        if (chatOperation.current === operation) chatOperation.current=null;
      });
  }
  async function resumeChat() {
    const target = bound.ref.sessionId;
    if (chatOperation.current || pendingSplits.current.has(target)) return;
    pendingSplits.current.add(target);
    const operation = {};
    chatOperation.current = operation;
    try {
      // The file may have changed since the user saw the target.
      const saved = await getProjectSession(currentProject, projectRoot).catch(() => null);
      if (chatOperation.current !== operation) return;
      if (!saved || saved.cwd !== bound.cwd || saved.ref.provider !== bound.ref.provider ||
          saved.ref.sessionId !== bound.ref.sessionId) {
        setBound(null);
        setInvalidBinding(true);
        setNotice('');
        return;
      }
      await openSessionLink(saved.ref, {cwd:saved.cwd});
      if (chatOperation.current === operation) setNotice('Opened linked chat.');
    } catch (error) {
      if (chatOperation.current === operation) setNotice(error.message);
    } finally {
      pendingSplits.current.delete(target);
      if (chatOperation.current === operation) chatOperation.current = null;
    }
  }
  const detailActions = [];
  if (detail && canLink && !panel) {
    if (app && !appPending) {
      if (!changedRegistration) {
        detailActions.push({key:'Enter', label:appAction(app.status), run:() => runApp('open', app)});
      }
      if (['running','error'].includes(app.status)) {
        detailActions.push({key:'s', label:'Stop app', run:() => runApp('stop', app)});
      }
    }
    if (!changedRegistration) detailActions.push({key:'l', label:'run history', run:() => {
      setNotice('');
      setPanel('history');
      setScroll(0);
    }});
    if (bound && !changedRegistration) {
      detailActions.push({key:'g', label:'open linked '+bound.ref.provider+' chat', run:resumeChat});
    } else if (projectRoot && !changedRegistration) {
      detailActions.push({key:'g', label:invalidBinding ? 'relink a Codex chat' : 'link a Codex chat', run:() => {
        setNotice('');
        setPanel('chats');
      }});
    }
    if (sameSnake) detailActions.push({key:'p', label:'play Snake', run:playSnake});
  }

  useInput((input,key)=>{
    if (key.eventType === 'release') return;
    if (!props.canHandleInput() && !key.tab && !key.escape) {
      if (pendingEditor.current && input && !key.ctrl && !key.meta && !key.return) pasteText(input);
      return;
    }
    if (key.return && key.eventType === 'repeat') return;
    if (active && (panel === 'add-app' || panel === 'manual-chat')) {
      if (key.return && edited.current) return;
      if (!key.return) holdForRead(edited);
    }
    if (active && panel === 'add-app') {
      if (key.tab || key.meta) return;
      if (key.escape) {
        setNotice('');
        return;
      }
      if (registering.current) return;
      if (key.return && !key.ctrl) registerFolder();
      else if (key.backspace || key.delete) setFolder(value => value.slice(0, -1));
      else if (key.ctrl && input === 'u') setFolder('');
      else if (!key.ctrl && input) appendFolder(input);
      return;
    }
    if(key.ctrl||key.meta)return;
    if(key.escape || key.tab){
      chatOperation.current=null;
      if(key.escape) {
        if (sample && !props.detail) setSample(false);
        setConfirm(null);
        if(panel)setScroll(0);else setOlder(false);
        setNotice('');
      }
      return;
    }
    if (panel === 'manual-chat') {
      if (key.return) {
        props.deferInput();
        if (validManualLink) linkChat(manualLink.trim());
        else setNotice('Paste a Codex chat link.');
      } else if (key.backspace || key.delete) {
        setManualLink(value => value.slice(0,-1));
      } else if (input) {
        setManualLink(value => (value + input).slice(0,200));
      }
      return;
    }
    if(sample){if(input==='v'&&!props.detail)setSample(false);return;}
    if(!active || loading)return;
    const step=key.downArrow||input==='j'?1:key.upArrow||input==='k'?-1:0;
    if (key.eventType === 'repeat' && !step) return;
    // Outside editors, one terminal read can invoke at most one local command.
    // The parent owns handoffs and quit.
    if (key.return || navigationKey(key) || (input.length === 1 && input !== 'h' && input !== 'q')) props.deferInput();
    if(confirm){
      if(key.return)act(confirm);else if(input==='n')setConfirm(null);
      return;
    }
    if(detail){
      if (panel === 'chats') {
        if (step && chats?.length) {
          setChatIndex(i => Math.max(0,Math.min(chats.length-1,i+step)));
        }
        if (input==='m') {
          setNotice('');
          setManualLink('');
          openEditor('manual-chat');
        }
        if (key.return && chats?.[chatIndex]) {
          const chat = chats[chatIndex];
          linkChat('codex '+chat.id,chat.label);
        }
        return;
      }
      const jump = jumpOffset(key, scroll, last, space);
      if (jump !== null) {
        props.deferInput();
        setScroll(jump);
        return;
      }
      if (step) setScroll(s => Math.max(0, Math.min(last, Math.min(s, last) + step)));
      if (historyOpen) {
        if (input === 'l') {
          if (panel === 'list-history') setDetail(false);
          setPanel(null);
          setScroll(0);
        }
        return;
      }
      if (canLink) {
        const pressed = key.return ? 'Enter' : input.length === 1 ? input : null;
        detailActions.find(action => action.key === pressed)?.run();
        return;
      }
      if (current.kind === 'setup') {
        if (key.return) {
          setSetup(localSetup());
          setScroll(0);
          setNotice('Local settings rechecked.');
        }
        return;
      }
      if (current.kind === 'recorded') {
        if (input === 'l' && current !== treasury && !recording.error) {
          const trace = readRestore();
          setRecording(trace);
          setPanel(trace.error ? null : 'history');
          setScroll(0);
        } else if (key.return && !panel) {
          if (current === treasury) {
            setRecording(checkTreasury());
            setScroll(0);
          } else {
            openRecording(recording.error ? current : treasury);
          }
        }
        return;
      }
      if(input==='p'&&current.kind==='research'&&previousFull){setOlder(!older);setScroll(0);setSourceIndex(0);}
      if(current.kind==='research'&&verifiedSources.length>1&&(input==='['||input===']')){
        const increment=input===']'?1:-1;
        setSourceIndex((sourceIndex+increment+verifiedSources.length)%verifiedSources.length);
      }
      if(current.kind==='research'&&input==='r'&&!busy)prepare('replay');
      if(input==='o'&&current.kind==='research'&&selectedSource)openOriginal(selectedSource.source).then(()=>setNotice('Opened publisher.'),e=>setNotice(e.message));
      return;
    }
    if (input === 'a') {
      setFolder('');
      setNotice('');
      openEditor('add-app');
      return;
    }
    if (key.return && current.kind === 'recorded') {
      openRecording(current);
      return;
    }
    if (step) {
      setNotice('');
      setChosen(rows[Math.max(0,Math.min(rows.length-1,index+step))]);
    } else if (input==='v'||(key.return&&current.kind==='example')) {
      setSample(true);
      setNotice('');
    } else if (input==='l' && canLink) {
      openSelected('list-history');
    } else if(key.return && current.kind !== 'missing'){
      if (['compare', 'experiment', 'search-review', 'search-checks'].includes(current.kind)) return openSelected(current.kind);
      if (current.kind === 'setup') {
        if (ArchilSetup) return openSelected('setup');
        setSetup(localSetup());
      }
      openSelected();
      if (app && !appPending) runApp('open', app);
    }
    else if(!busy&&(input==='c'||input==='r'))prepare(input==='c'?'collect':'replay');
  },{isActive:active && !props.delegated});
  const lines=[];
  let selectedLine = 0, selectedStart = Infinity;
  const add=(v,kind)=>{for(const text of wrapParagraph(visibleText(v),Math.max(1,width)))lines.push({text,kind});};
  if (loading || props.delegated) {
    add('Opening projects…', 'muted');
  }else if (panel === 'add-app') {
    add('Add a prepared app', 'title');
    add('Enter the project folder containing sidework-app.json.');
    add('Opening this app runs its declared command and uploads its listed files to your Archil sandbox.', 'muted');
    add('Folder', 'label');
    add(folder || '/path/to/project');
    selectedLine = lines.length - 1;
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
  }else if(detail && current.kind === 'setup'){
    setupDetail(add, setup);
  }else if(detail && current.kind === 'recorded'){
    recordedDetail(add, current, recording, panel === 'history');
  }else if (detail && changedRegistration) {
    add(app ? 'App changed' : 'App unavailable', 'title');
    add('Esc to choose a project.');
  }else if (detail && isApp && app && appDetail && !app.invalidEvents) {
    appDetail(add, app, historyOpen);
  }else if(detail && isApp){
    add(middleText(visibleText(app?.name) || 'App unavailable', width), 'title');
    if (app?.invalidEvents) add('Invalid event skipped.', 'label');
    if (historyOpen) {
      add('Run history', 'label');
      if (!app?.events.length && !app?.invalidEvents) add('No sandbox events recorded yet.');
      for (const event of app?.events || []) {
        // Only the recovery renderer can establish a match across a complete sequence.
        const unverified = event.phase === 'Saved file restored';
        const phase = unverified ? 'Restore not verified' : event.phase;
        add(phase + ' · ' + new Date(event.time).toISOString().slice(11, 19) + ' UTC', 'label');
        if (!unverified && event.detail) add(event.detail);
      }
    } else if (app) {
      const status = {ready: 'Ready to open', starting: 'Starting sandbox…', running: 'Private preview running',
        stopped: 'Sandbox stopped', error: 'Preview unavailable'};
      add(status[app.status] || 'Checking sandbox…', 'label');
      const lastEvent = !app.invalidEvents && app.events.at(-1);
      if (lastEvent && ['stopped','error'].includes(app.status)) {
        add(lastEvent.detail || lastEvent.phase);
      }
    }
  }else if (detail && isSnake && !sameSnake) {
    add('Preview unavailable', 'title');
    add(snake ? 'Choose Snake again in Projects.' : 'Esc to choose a project.');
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
    const heading = resultHeading(current, report, width);
    add(heading.text, 'title');
    add(card.outcome);
    if (report?.status === 'incomplete' && typeof report.result === 'string' && report.result.trim()) {
      add(report.result);
    }
    for (const line of resultLines(card, row.project, width)) add(line, 'muted');
    if (heading.fullTitle) add(heading.fullTitle);
    if (stringWidth(visibleText(row.project)) > width * 2) add(visibleText(row.project));
    if (historyOpen) {
      add(report ? 'Run history' : 'Reading saved events…','label');
      if (report?.status === 'unavailable') add('History unavailable.', 'muted');
      else if (report?.invalidEvents) add('Invalid event skipped.', 'label');
      else if (report && !report.events.length) add('No attempt events recorded.','muted');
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
      add('Run '+card.id,'muted');
      if (card.evidence.source) add('Source '+card.evidence.source,'muted');
      if (card.evidence.artifact) add('Result '+card.evidence.artifact,'muted');
      if (card.evidence.snapshot) add('Snapshot '+card.evidence.snapshot,'muted');
    } else {
      const files = report?.files || row.files || [];
      if (files.length) {
        add(row.kind === 'sync' ? 'Selected files' : 'Files checked','label');
        for (const file of files) add(file);
      }
    }
  }else if(detail){
    add('Django release check','title');
    if(!result)add('Press Esc, then c to collect the dated release notes. Use r to try another rule on the same saved notes.');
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
    if (live.length && !runtimeError) {
      add(activeCount?activeCount+' new project '+(activeCount===1?'result':'results'):'Up to date','muted');
    }
    if (pending) add('Still checking your projects…', 'muted');
    if(runtimeError)add(runtimeError,'muted');
    if(registryError)add(registryError,'muted');
    for(const entry of rows){
      if (entry === recordedResults[0]) {
        add('');
        add('Recorded on Archil', 'title');
      }
      if (entry === setupEntry) {
        add('');
        add('Your workspace', 'title');
      }
      const selected = entry === current;
      const partial = entry.kind === 'research' && newestResearch?.status === 'incomplete';
      let headline = entry.headline;
      if (partial) {
        headline = 'Django · Incomplete' + (selected ? '' : ' · '+newestResearch.checked+'/'+newestResearch.total);
      }
      const prefix = selected ? '› ' : entry.changed ? '  • ' : '  ';
      const result = entry.run && resultHeading(entry, selected ? report : null, width - prefix.length, selected && height >= 8);
      if (selected && result) selectedStart = lines.length;
      const text = result?.text ?? headline;
      lines.push({text:rowText(prefix+text,width),kind:selected?'selected':undefined,ackIds:entry.changed?entry.ackIds:[]});
      if (result?.extra) add(result.extra, 'label');
      if (selected) {
        if (partial) {
          add(newestResearch.checked+' of '+newestResearch.total+' sources checked');
        }
        if (card) {
          for (const text of wrapParagraph(card.outcome, width, 2)) lines.push({text});
        }
      }
      if (entry.run) {
        const summary = selected ? card : resultCard(entry.run);
        for (const line of resultLines(summary, entry.run.project, width)) add(line, 'muted');
      }
      if (selected) selectedLine = lines.length - 1;
    }
  }
  if(history.issues?.length && (!detail || current.kind==='research')){
    add('Integrity check · '+history.issues.length+' unavailable evidence record'+(history.issues.length===1?'':'s'),'label');
    if(detail)for(const issue of history.issues)add(issue.kind+'/'+issue.name+' · '+issue.error,'muted');
  }
  const feedback=[];
  if (panel === 'add-app') {
    if (height < 10 || lines.length > height - 3) feedback.push('Open uploads and runs code');
    if (notice) feedback.push(notice);
    feedback.push(adding ? 'Adding locally…' : 'Enter trust and add');
  }else if(confirm){
    if(confirm.kind==='collect')feedback.push('Collect two Django sources?');
    else {
      feedback.push('Saved '+date(confirm.snapshot.observedAt)+' · '+confirm.snapshot.snapshotId.slice(0,8));
      feedback.push(confirm.originalRule?'Original Python '+confirm.originalRule.join(' + '):'Original rule: none run yet');
      feedback.push('Replay Python '+confirm.rule.join(' + '));
    }
    feedback.push('Enter run · n cancel');
  }else{
    if (notice && !historyOpen) {
      const namedNotice = app?.name && !panel && notice.includes(app.name);
      feedback.push(namedNotice ? middleText(visibleText(notice), width) : notice);
    }
    if (!loading && !detail && !sample) {
      const action = card?.action.label || current.action || (isApp && app ? appAction(app.status) :
        current.kind === 'example' ? 'Open walkthrough' : 'View result');
      if (current.kind === 'missing') feedback.push('↑↓ select another project');
      else if (appPending) feedback.push('Enter View progress');
      else feedback.push((card?.action.key ?? 'Enter') + ' ' + action);
      if (['search-review', 'search-checks'].includes(current.kind) && height >= 8) feedback.push('Local · $0 · No uploads');
      if (canLink && height < 8) feedback.push('l run history · a add app');
      else {
        if (canLink) feedback.push('l run history');
        feedback.push('a add app');
      }
    }
    if (detail && current.kind === 'setup') feedback.push('Enter Recheck local files');
    if (detail && current.kind === 'recorded' && !panel) {
      feedback.push('Enter ' + recordedAction(current, recording));
      if (current !== treasury && !recording.error) feedback.push('l View the run trace');
    }
    const compactRun = height < 8 && detail && !panel && current.kind === 'run';
    if (invalidBinding && detail && !panel) {
      feedback.push(projectRoot || compactRun ? 'Chat link invalid.' : 'Chat link invalid. Relink this project.');
    }
    if (detail && appPending && !panel && !notice) feedback.push('Request in progress…');
    if (compactRun) {
      const actions = detailActions.map(({key, label}) => {
        if (key !== 'g') return key + ' ' + label;
        return bound ? 'g chat' : invalidBinding ? 'g relink' : 'g link';
      });
      feedback.push(actions.join(' · '));
    } else {
      for (const action of detailActions) {
        feedback.push(action.key + ' ' + action.label);
        if (action.key === 'g' && bound?.label && height >= 8) feedback.push(rowText(visibleText(bound.label), width));
      }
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
  const reserved = detail && !panel && current.kind === 'run' ? 3 : 1;
  const footer = feedback.flatMap(text => wrapParagraph(visibleText(text), width)).slice(reserved - height);
  const space=height-footer.length;
  const last=Math.max(0,lines.length-space);
  // Keep the answer above its metadata even at the minimum supported height.
  const start = detail && panel !== 'chats' ? Math.min(scroll, last)
    : Math.min(selectedStart, Math.max(0, selectedLine - space + 1));
  const shown=lines.slice(start,start+space);
  const shownIds = JSON.stringify(shown.flatMap(line => line.ackIds || []));
  useEffect(()=>{
    if(active&&!sample&&!detail&&shownIds !== '[]')markPresented(JSON.parse(shownIds)).catch(e=>setNotice(e.message));
  },[active,sample,detail,shownIds]);
  if (panel === 'compare') return h(Compare, props);
  if (panel === 'search-review' || panel === 'search-checks') {
    const Content = panel === 'search-review' ? SearchReview : SearchChecks;
    return h(Content, {active, width, height, canHandleInput:props.canHandleInput, onCheckHint:props.onCheckHint,
      deferInput:props.deferInput, onClose:props.onClose});
  }
  if (panel === 'experiment') {
    return h(Box, {width, height, display: active ? 'flex' : 'none'},
      h(Experiment, {active, width, height, canHandleInput:props.canHandleInput, onClose:props.onClose, onEditingChange:props.onEditingChange, onBadge:props.onBadge}));
  }
  if(sample)return h(Recording,{...props});
  if(!active)return null;
  if (panel === 'setup') return h(ArchilSetup, {width, height, canHandleInput:props.canHandleInput, onClose:props.onClose, onSwitch:props.onSwitch});
  return h(Box,{width,height,flexDirection:'column',overflow:'hidden'},
    shown.map(({text,kind},i)=>h(Text,{key:i,...styles[kind],wrap:'truncate-end'},text||' ')),
    footer.length?h(Box,{marginTop:'auto',flexDirection:'column'},footer.map((text,i)=>
      h(Text,{key:i,color:accent,wrap:'truncate-end'},text))):null);
}
