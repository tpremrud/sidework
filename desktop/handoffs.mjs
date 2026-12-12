import React, {useEffect, useRef, useState} from 'react';
import {Text, Box, useInput, usePaste} from 'ink';
import {middleText} from './text.mjs';
import {checkedReport, readSummaries, resultCard, runIdentity} from './brief-data.mjs';
import {holdForRead, navigationKey} from './input-batch.mjs';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const h = React.createElement;
const script = fileURLToPath(new URL('../runtime/sidework.py', import.meta.url));
const fields = ['Project name', 'Existing folder', 'Selected files (comma separated)', 'Current task',
  'Trusted .py or .sh check (one selected file)', 'Run check on each new sync? (yes/no)',
  'Worker (local/archil)'];

function call(...args) {
  const python = process.env.SIDEWORK_PYTHON || 'python3';
  try {
    return JSON.parse(execFileSync(python, [script, ...args], {encoding: 'utf8', maxBuffer: 8 * 1024 * 1024, stdio: ['ignore', 'pipe', 'pipe']}));
  } catch (e) {
    try { throw new Error(JSON.parse(e.stderr).error); }
    catch (cause) { if (!(cause instanceof SyntaxError)) throw cause; }
    throw new Error(String(e.stderr || e.message).trim());
  }
}

function clean(value) { return String(value || '').replace(/[\u0000-\u001f\u007f-\u009f]/g, ' '); }

const projectKey = project => JSON.stringify([project.name, project.config_digest]);
const runKey = item => JSON.stringify([item.id, item.project, item.root, item.task, item.kind, item.backend, item.snapshot]);

// Select the first arrival once. A lost selection stays unavailable until the reader moves.
function retain(rows, previous, key) {
  if (previous === undefined) return rows.length ? key(rows[0]) : undefined;
  return rows.some(row => key(row) === previous) ? previous : null;
}

export function Handoffs({active, close, width, height, canHandleInput, deferInput}) {
  const [items, setItems] = useState([]);
  const [skipped, setSkipped] = useState(false);
  const [detail, setDetail] = useState(null);
  const [projects, setProjects] = useState([]);
  const [selectedRun, selectRun] = useState();
  const [selectedProject, selectProject] = useState();
  const [message, setMessage] = useState('');
  const [answers, setAnswers] = useState(null);
  const [input, setInput] = useState('');
  const edited = useRef(false);
  const [preview, setPreview] = useState(null);
  function refresh() {
    try {
      const {rows:runs, skipped} = readSummaries(call('runs', '--metadata-only'));
      const listed = call('projects');
      if (!listed.every(row => typeof row?.name === 'string')) throw new Error();
      setSkipped(skipped);
      setItems(runs);
      setProjects(listed);
      selectRun(key => retain(runs, key, runKey));
      selectProject(key => retain(listed, key, projectKey));
    } catch {
      setSkipped(false);
      setMessage('Could not reload handoffs.');
      setProjects([]);
      setItems([]);
      selectProject(null);
      selectRun(null);
    }
  }
  useEffect(() => { refresh(); const timer = setInterval(refresh, 2500); return () => clearInterval(timer); }, []);
  const projectIndex = projects.findIndex(project => projectKey(project) === selectedProject);
  const index = items.findIndex(item => runKey(item) === selectedRun);
  const project = projects[projectIndex];
  const item = items[index];
  const worker = project?.config?.backend;
  const canSubmit = (worker === 'local' || worker === 'archil') &&
    typeof project?.config_digest === 'string' && /^[a-f0-9]{64}$/.test(project.config_digest);
  const backend = worker === 'archil' ? ' · Archil' : worker === 'local' ? ' · Local' : '';
  const identity = item && runIdentity(item);
  // A metadata poll cannot detect changed saved bytes while the result is off screen.
  const viewingRun = active && !answers && !preview;
  useEffect(() => {
    if (!viewingRun || item?.status !== 'ready' || item.kind === 'sync') {
      setDetail(null);
      return;
    }
    let value;
    try { value = call('show', item.id); }
    catch { /* Use the same unavailable state as a mismatched reply. */ }
    setDetail(checkedReport(item, value));
  }, [viewingRun, identity, item?.status]);
  const report = detail?.identity === identity && detail?.listedStatus === item?.status ? detail : null;
  const card = item && resultCard(item, report);
  usePaste(text => {
    if (active && answers && canHandleInput()) {
      holdForRead(edited);
      setInput(value => value + text);
    }
  });
  useInput((ch, key) => {
    if (!active || !canHandleInput() || key.eventType === 'release' || key.ctrl || key.meta || key.tab) return;
    if (key.eventType === 'repeat' && (!answers || key.return)) return;
    if (key.return && edited.current) return;
    if (answers && !key.return) holdForRead(edited);
    if (key.escape || key.return || (!answers && (navigationKey(key) ||
        ['p', 'i', 's', 'r', 'd'].includes(ch)))) deferInput();
    try {
      if (key.escape) {
        if (answers || preview) { setAnswers(null); setPreview(null); setInput(''); }
        else close();
        return;
      }
      if (preview) {
        if (key.return) {
          const receipt = call('confirm', ...preview.args, '--preview', preview.confirmation);
          setMessage('Submitted ' + receipt.id); setPreview(null); refresh();
        }
        return;
      }
      if (answers) {
        if (key.backspace || key.delete) { setInput(v => v.slice(0,-1)); return; }
        if (!key.return) { if (!key.ctrl && !key.meta) setInput(v => v + ch); return; }
        if (!input.trim()) return;
        if (answers.length === 5 && !['yes', 'no'].includes(input.trim())) throw new Error('Choose yes or no.');
        if (answers.length === 6 && !['archil', 'local'].includes(input.trim())) throw new Error('Choose local or archil.');
        const next = [...answers, input.trim()];
        if (next.length < fields.length) { setAnswers(next); setInput(''); return; }
        const [name, root, selection, task, check, auto, backend] = next;
        const args = [name, root, '--task', task, '--check', check, '--backend', backend];
        for (const file of selection.split(',').map(f => f.trim())) args.push('--file', file);
        if (auto === 'yes') args.push('--auto');
        const result = call('preview', ...args);
        setPreview({args, project:name, files: result.files, confirmation: result.confirmation}); setAnswers(null); setInput(''); setMessage('');
        return;
      }
      if (ch === 'i') { setAnswers([]); setInput(''); setMessage(''); }
      if (ch === 'd') setMessage('Controller launch requested. Log: ' + call('start').log);
      if ((ch === 's' || ch === 'r') && canSubmit) {
        try {
          const receipt = call(ch === 's' ? 'sync' : 'run', project.name, '--expect-config', project.config_digest);
          setMessage('Submitted ' + receipt.id);
        } catch (error) {
          selectProject(null);
          setMessage(error.message.startsWith('Project settings changed') ?
            'Project settings changed.' : 'No receipt. Check runs before retrying.');
        }
        refresh();
      }
      if (ch === 'p' && projects.length) {
        selectProject(projectKey(projects[(projectIndex + 1) % projects.length]));
        setMessage('');
      }
      if ((key.upArrow || key.downArrow) && items.length) {
        const next = Math.max(0, Math.min(items.length - 1, index + (key.upArrow ? -1 : 1)));
        selectRun(runKey(items[next]));
      }
    } catch (e) { setMessage(e.message); }
  });
  if (!active) return null;
  if (answers) return h(Box,{flexDirection:'column'},h(Text,null,'Import existing work'), h(Text,null,fields[answers.length]),h(Text,null,'> ' + clean(input)),h(Text,{dimColor:true},'Enter next · Esc cancel'),h(Text,null,clean(message)));
  if (preview) return h(Box,{flexDirection:'column'},h(Text,null,'Import ' + clean(preview.project)), h(Text,null,preview.files.map(clean).join(' · ')),h(Text,null,'Enter sync selected files · Esc cancel'),h(Text,null,clean(message)));
  return h(Box,{flexDirection:'column',height,overflow:'hidden'},
    h(Text,{bold:true},'Project handoffs'),
    h(Text,{dimColor:true},'i import · d start controller · p project' + (canSubmit ? ' · s sync · r run' : '')),
    project ? h(Text,null,'Project: ' + middleText(clean(project.name), width - 9 - backend.length) + backend) :
      h(Text,null,selectedProject === null ? 'Project unavailable · p choose' : 'Project: none'),
    project && !canSubmit && h(Text,null,'Update SideWork to run or sync.'),
    !project && projects.length > 0 && h(Text,null,projects.length + (projects.length === 1 ? ' project' : ' projects')),
    h(Text,null,item ? (index+1)+'/'+items.length+'  '+clean(item.project)+'  '+clean(report?.status || item.status) :
      selectedRun === null ? 'Run unavailable · ↑↓ choose' : 'No submitted runs'),
    item && h(Text,null,clean(item.task)), card && h(Text,null,card.outcome),
    item && h(Text,{dimColor:true},clean(item.id)),
    skipped && h(Text,null,'Unreadable checks skipped.'),
    h(Text,null,clean(message)),h(Text,{dimColor:true},'↑/↓ runs · Esc back'));
}
