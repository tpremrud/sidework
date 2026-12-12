import React, {useEffect, useMemo, useRef, useState} from 'react';
import {Text, Box, useInput, usePaste} from 'ink';
import {middleText, wrapParagraph} from './text.mjs';
import {visibleText} from './job-client.mjs';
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
  const [inspection, setInspection] = useState(null);
  const [scroll, setScroll] = useState(0);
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
  // Five rows for a selected run, three for the project and its controls.
  const showControls = !item || height >= 8;
  const canSubmit = (worker === 'local' || worker === 'archil') &&
    typeof project?.config_digest === 'string' && /^[a-f0-9]{64}$/.test(project.config_digest);
  const backend = worker === 'archil' ? ' · Archil' : worker === 'local' ? ' · Local' : '';
  const identity = item && runIdentity(item);
  // A metadata poll cannot detect changed saved bytes while the result is off screen.
  const viewingRun = active && !answers && !preview;
  const sameAttempt = !inspection || (item?.status === 'ready' && identity === inspection.identity);
  // Refresh the saved bytes on Enter, each poll while inspecting and on Escape.
  const inspectedItem = inspection && item;
  useEffect(() => {
    if (!viewingRun || !sameAttempt || item?.status !== 'ready') {
      setDetail(null);
      return;
    }
    let value;
    try { value = call('show', item.id); }
    catch { /* Use the same unavailable state as a mismatched reply. */ }
    setDetail(checkedReport(item, value));
  }, [viewingRun, identity, item?.status, sameAttempt, inspectedItem]);
  const report = detail?.identity === identity && detail?.listedStatus === item?.status ? detail : null;
  // A sync has a saved file list, never check output.
  const result = report?.status === 'ready' && item.kind !== 'sync' ? report.result : null;
  const available = report?.status === 'ready' && (item.kind === 'sync' || !!visibleText(result));
  const title = item && middleText(visibleText(item.task) || 'Project sync', width);
  const page = height - 2;
  const evidence = useMemo(() => {
    if (!inspection) return [];
    if (!sameAttempt || (report && (!available || result !== inspection.result))) return ['Evidence unavailable.'];
    if (!report) return ['Checking saved evidence…'];
    const card = resultCard(item, report);
    const lines = [title, ...(result?.trim() || card.outcome).split(/\r?\n/)];
    if (item.files?.length) {
      lines.push(item.kind === 'sync' ? 'Selected files' : 'Files checked');
      for (const raw of item.files) {
        const file = visibleText(raw);
        const unsafe = !file || file !== raw || /^(\/|[a-z]:)/i.test(file) || file.includes('\\') || file.split('/').includes('..');
        lines.push(unsafe ? 'Path withheld' : file);
      }
    }
    lines.push('Run ' + item.id, 'Attempt ' + (item.attempt ?? 'unknown') + ' · ' + card.provenance);
    return lines.flatMap(line => wrapParagraph(visibleText(line), width));
  }, [inspection, sameAttempt, report, result, available, item, title, width]);
  const last = Math.max(0, evidence.length - page);
  const start = Math.min(scroll, last);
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
      if (inspection) {
        if (key.escape) { setInspection(null); setDetail(null); }
        else if (key.home) setScroll(0);
        else if (key.end) setScroll(last);
        else if (key.downArrow || key.upArrow) setScroll(Math.max(0, Math.min(last, start + (key.downArrow ? 1 : -1))));
        return;
      }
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
      if (key.return && available) {
        setInspection({identity, result});
        setDetail(null);
        setScroll(0);
        return;
      }
      if (!showControls && !key.upArrow && !key.downArrow) return;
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
  const line = (text, style) => h(Text, {wrap:'truncate-end', ...style}, text);
  const muted = {dimColor:true};
  if (inspection) {
    return h(Box, {flexDirection:'column', height, overflow:'hidden'},
      line('Saved evidence', {bold:true}),
      ...evidence.slice(start, start + page).map(text => line(text || ' ')),
      last > 0 && line('↑↓ scroll · Home/End', muted));
  }

  const status = report?.status || item?.status;
  const position = (index + 1) + '/' + items.length;
  const card = item && resultCard({...item, error:null}, report);
  // Bound each field before Ink lays out the column. A long task must never shrink the verdict.
  const runLabel = item && middleText(visibleText(item.project), width - position.length - status.length - 4);
  const outcome = status === 'invalid' ? 'The saved result could not be verified.' : card?.outcome;
  const controls = showControls ? [
    project ? line('Project: ' + middleText(visibleText(project.name), width - 9 - backend.length) + backend) :
      line(selectedProject === null ? 'Project unavailable · p choose' : 'Project: none'),
    line('p project' + (canSubmit ? ' · s sync · r run' : ''), muted),
    line('i import · d start controller', muted),
    message && line(clean(message)),
    project && !canSubmit && line('Check project settings.'),
    !project && projects.length > 0 && line(projects.length + (projects.length === 1 ? ' project' : ' projects')),
    skipped && line('Unreadable checks skipped.'),
  ].filter(Boolean) : [];
  const limit = Math.max(1, Math.min(3, height - 4 - controls.length));
  const first = visibleText(result?.trimStart().split('\n', 1)[0]);
  const summary = [
    line(showControls ? 'Project handoffs' : 'Project handoffs · enlarge', {bold:true}),
    item ? line(position + '  ' + runLabel + '  ' + status) :
      line(selectedRun === null ? 'Run unavailable · ↑↓ choose' : 'No submitted runs'),
    item && line(title, {bold:true}),
    ...(item ? wrapParagraph(first || outcome, width, limit).map(text => line(text)) : []),
    item && line((available ? 'Enter evidence' : 'No evidence') + ' · ↑↓ runs', muted),
  ].filter(Boolean);
  return h(Box, {flexDirection:'column', height, overflow:'hidden'},
    ...summary, ...controls.slice(0, height - summary.length));
}
