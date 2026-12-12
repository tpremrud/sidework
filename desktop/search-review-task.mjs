import React, {useEffect, useRef, useState} from 'react';
import {Box, Text, useInput} from 'ink';
import {checkReview, lossId} from './search-review-data.mjs';
import {gradeAnswer, prepareTask, taskFiles, unchanged} from './search-review-files.mjs';
import {wrapParagraph} from './text.mjs';

const h = React.createElement;
const accent = '#89c7b6';
const base = process.env.SIDEWORK_DATA_DIR ? '$SIDEWORK_DATA_DIR/'
  : process.env.XDG_DATA_HOME ? '$XDG_DATA_HOME/sidework/' : '~/.local/share/sidework/';

function outcome(add, answer) {
  const {result, example} = answer;
  add((example ? 'Example reply' : 'Imported reply') + ' · ' + result.correct + ' of 2 exact', 'title');
  add(example ? 'Saved sample · No agent ran' : 'Local file · Author unknown', 'muted');
  add('');
  for (const row of result.cases) {
    const lights = row.id === lossId;
    const product = lights ? (row.correct ? 'LED strips' : 'curtains') : (row.correct ? 'machine' : 'book');
    add(lights ? 'Pink lights' : 'Viking sewing machine', 'label');
    add(product + ' · ' + (row.correct ? 'Exact' : lights ? 'Irrelevant' : 'Complement'));
  }
  add('');
  add(result.correct === 2 ? 'Turn both into regression tests.' : 'Keep the lights and the machine together.');
  add('Check a blind sample before shipping.');
}

export function AgentTask({review, width, height, canHandleInput, deferInput, onClose}) {
  const [files, setFiles] = useState(null);
  const [saved, setSaved] = useState(false);
  const [notice, setNotice] = useState('');
  const [answer, setAnswer] = useState(null);
  const [busy, setBusy] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const pending = useRef(null);

  function unavailable() {
    setFiles(null);
    setAnswer(null);
    setNotice('Task files unavailable');
    setBusy(false);
  }
  useEffect(() => {
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    prepareTask(review, controller.signal).then(task => {
      if (controller.signal.aborted) return;
      setSaved(taskFiles(task));
      setFiles(task);
      setNotice('');
      setBusy(false);
    }).catch(() => { if (!controller.signal.aborted) unavailable(); });
    return () => controller.abort();
  }, [review, attempt]);

  useEffect(() => {
    if (!files || busy) return;
    const timer = setInterval(() => {
      try {
        if (saved !== taskFiles(files)) return unavailable();
        if (!answer || unchanged(files, answer)) return;
      } catch {
        if (!answer) return unavailable();
      }
      setAnswer(null);
      setNotice(answer.example ? 'Example changed' : 'Reply changed · Recheck');
    }, 500);
    return () => clearInterval(timer);
  }, [answer, files, busy, saved]);

  async function grade(example) {
    const {signal} = pending.current;
    setBusy(true);
    try {
      const checked = await gradeAnswer(review, files, example, signal);
      if (signal.aborted) return;
      if (checked.issue) setNotice(checked.issue);
      else { setAnswer(checked); setNotice(''); }
    } catch {
      if (!signal.aborted) setNotice(example ? 'Example unavailable' : 'Invalid reply · No grade');
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  useInput((input, key) => {
    if (!canHandleInput() || key.eventType === 'release' || key.eventType === 'repeat'
      || key.meta || key.ctrl || key.tab) return;
    if (key.escape) {
      deferInput();
      if (answer) setAnswer(null);
      else onClose();
      return;
    }
    if (busy || answer) return;
    deferInput();
    try {
      checkReview(review);
      if (!files) {
        if (key.return) setAttempt(attempt + 1);
      } else if (input === 'e' || (input === 'g' && saved)) {
        grade(input === 'e');
      } else if (key.return && !saved) {
        if (!taskFiles(files, true)) return unavailable();
        setSaved(true);
      }
    } catch {
      unavailable();
    }
  });

  const rows = [];
  const add = (value, kind) => {
    for (const text of wrapParagraph(value, width)) rows.push({text, kind});
  };
  const actions = [];
  if (busy) {
    add('Checking local files…', 'title');
  } else if (!files) {
    add(notice, 'title');
    add('Check the saved assignment and TASK.md. Move changed files aside before retrying.');
    actions.push('Enter retry');
  } else if (answer) {
    outcome(add, answer);
    actions.push('Esc back to task');
  } else {
    add(saved ? 'Task saved · 2 cases' : 'Task for Codex or your agent', 'title');
    if (saved) {
      add('Give your agent only TASK.md.');
      add('Save its JSON as reply.json in the same folder.');
      add('');
      add(base, 'label');
      add('search-review/agent/', 'label');
      add('');
      add('No agent started here.');
      actions.push('g Check reply.json', 'e Example reply');
    } else {
      add('2 cases · 4 products');
      add('');
      add('Fix the pink lights result.');
      add('Keep the sewing machine.');
      add('');
      add('Save the queries, product options and reply format. The answer key stays here.');
      add('Only you share the task.');
      actions.push('Enter save locally', 'e Example reply');
    }
    if (notice) add(notice, 'label');
    actions.push('Offline · 0 model calls');
  }
  return h(Box, {width, height, flexDirection:'column', overflow:'hidden'},
    rows.slice(0, height - actions.length).map(({text, kind}, key) =>
      h(Text, {key, bold:kind === 'title', color:kind === 'label' ? accent : undefined,
        dimColor:kind === 'muted', wrap:'truncate-end'}, text || ' ')),
    h(Box, {marginTop:'auto', flexDirection:'column'}, actions.map((text, key) =>
      h(Text, {key, color:accent, wrap:'truncate-end'}, text))));
}
