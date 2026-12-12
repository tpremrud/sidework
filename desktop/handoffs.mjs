import React, {useEffect, useState} from 'react';
import {Text, Box, useInput, usePaste} from 'ink';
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

export function Handoffs({active, close, height, canHandleInput, deferInput}) {
  const [items, setItems] = useState([]);
  const [detail, setDetail] = useState(null);
  const [projects, setProjects] = useState([]);
  const [index, setIndex] = useState(0);
  const [projectIndex, setProjectIndex] = useState(0);
  const [message, setMessage] = useState('');
  const [answers, setAnswers] = useState(null);
  const [input, setInput] = useState('');
  const [preview, setPreview] = useState(null);
  function refresh() {
    try { setItems(call('runs', '--metadata-only')); setProjects(call('projects')); }
    catch (e) { setMessage(e.message); }
  }
  useEffect(() => { refresh(); const timer = setInterval(refresh, 2500); return () => clearInterval(timer); }, []);
  const project = projects[projectIndex % (projects.length || 1)];
  const item = items[index % (items.length || 1)];
  useEffect(() => {
    if (item?.status !== 'ready' || item.kind !== 'check') {
      setDetail(null);
      return;
    }
    try { setDetail(call('show', item.id)); }
    catch (e) { setDetail(null); setMessage(e.message); }
  }, [item?.id, item?.attempt, item?.status]);
  const row = item && item.status === 'ready' && detail?.id === item.id && detail.attempt === item.attempt ? detail : item;
  usePaste(text => {
    if (active && answers && canHandleInput()) setInput(value => value + text);
  });
  useInput((ch, key) => {
    if (!active || !canHandleInput() || key.eventType === 'release' || key.ctrl || key.meta || key.tab) return;
    if (key.eventType === 'repeat' && (!answers || key.return)) return;
    if (key.escape || key.return || (!answers && ['p', 'i', 's', 'r', 'd'].includes(ch))) deferInput();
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
      if (ch === 's' && project) { setMessage('Submitted ' + call('sync', project.name).id); refresh(); }
      if (ch === 'r' && project) { setMessage('Submitted ' + call('run', project.name).id); refresh(); }
      if (ch === 'p') setProjectIndex(i => i + 1);
      if (key.upArrow) setIndex(i => Math.max(0, i - 1));
      if (key.downArrow) setIndex(i => Math.min(Math.max(0, items.length - 1), i + 1));
    } catch (e) { setMessage(e.message); }
  });
  if (!active) return null;
  if (answers) return h(Box,{flexDirection:'column'},h(Text,null,'Import existing work'), h(Text,null,fields[answers.length]),h(Text,null,'> ' + clean(input)),h(Text,{dimColor:true},'Enter next · Esc cancel'),h(Text,null,clean(message)));
  if (preview) return h(Box,{flexDirection:'column'},h(Text,null,'Import ' + clean(preview.project)), h(Text,null,preview.files.map(clean).join(' · ')),h(Text,null,'Enter sync selected files · Esc cancel'),h(Text,null,clean(message)));
  return h(Box,{flexDirection:'column',height,overflow:'hidden'},
    h(Text,{bold:true},'Project handoffs'),h(Text,{dimColor:true},'i import · d start controller · p project · s sync · r run'),
    h(Text,null,'Project: ' + clean(project?.name || 'none')),
    h(Text,null,items.length ? (index+1)+'/'+items.length+'  '+clean(row.project)+'  '+row.status : 'No submitted runs'),
    row && h(Text,null,clean(row.task)), row && h(Text,null,clean(row.error || row.result || row.source || 'Waiting for controller')),
    row && h(Text,{dimColor:true},clean(row.id)),h(Text,null,clean(message)),h(Text,{dimColor:true},'↑/↓ runs · Esc back'));
}
