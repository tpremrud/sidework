import React, {useEffect, useRef, useState} from 'react';
import {Box, Text, useInput} from 'ink';
import {checkReview, lossId} from './search-review-data.mjs';
import {answerVersion, gradeAnswer, prepareTask, previousTask, taskFiles} from './search-review-files.mjs';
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
  const [version, setVersion] = useState(2);
  const [prior] = useState(previousTask);
  const [files, setFiles] = useState(null);
  const [saved, setSaved] = useState(false);
  const [notice, setNotice] = useState('');
  const [lastCheck, setLastCheck] = useState(null);
  const answer = lastCheck?.result ? lastCheck : null;
  const [busy, setBusy] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const pending = useRef(null);

  function unavailable() {
    setFiles(null);
    setLastCheck(null);
    setNotice('Task files unavailable');
    setBusy(false);
  }
  useEffect(() => {
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    prepareTask(review, version, controller.signal).then(task => {
      if (controller.signal.aborted) return;
      setSaved(taskFiles(task));
      setFiles(task);
      setNotice('');
      setBusy(false);
    }).catch(() => { if (!controller.signal.aborted) unavailable(); });
    return () => controller.abort();
  }, [review, version, attempt]);

  function stillCurrent(check) {
    try {
      if (saved !== taskFiles(files)) throw new Error('Task changed');
    } catch {
      unavailable();
      return false;
    }
    if (check && answerVersion(files, check.example) !== check.digest) {
      setLastCheck(null);
      setNotice(check.example ? 'Example changed' : 'Reply changed · Recheck');
      return false;
    }
    return true;
  }

  useEffect(() => {
    if (!files || busy) return;
    const timer = setInterval(() => stillCurrent(lastCheck), 500);
    return () => clearInterval(timer);
  }, [lastCheck, files, busy, saved]);

  async function grade(example) {
    const {signal} = pending.current;
    const version = {example, digest:answerVersion(files, example)};
    setBusy(true);
    let checked;
    try {
      checked = await gradeAnswer(review, files, example, signal);
    } catch {
      checked = {issue:example ? 'Example unavailable' : 'Invalid reply · No grade'};
    }
    if (signal.aborted || !stillCurrent(version)) {
      if (!signal.aborted) setBusy(false);
      return;
    }
    setLastCheck({...version, ...checked});
    setNotice(checked.issue ?? '');
    setBusy(false);
  }

  useInput((input, key) => {
    if (!canHandleInput() || key.eventType === 'release' || key.eventType === 'repeat'
      || key.meta || key.ctrl || key.tab) return;
    if (key.escape) {
      deferInput();
      if (answer) setLastCheck(null);
      else onClose();
      return;
    }
    if (busy || answer) return;
    deferInput();
    try {
      checkReview(review);
      if ((version === 1 && input === '2') || (version === 2 && prior && input === '1')) {
        setLastCheck(null);
        setNotice('');
        setFiles(null);
        setBusy(true);
        setVersion(version === 1 ? 2 : 1);
      } else if (!files) {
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
    if (version === 1) actions.push('2 Current task');
    else if (prior) actions.push('1 Prior task');
  } else if (answer) {
    outcome(add, answer);
    actions.push('Esc back to task');
  } else {
    add(saved ? (version === 1 ? 'Prior task · 2 cases · v1' : 'Task saved · 2 cases · v2')
      : 'Task for Codex or your agent', 'title');
    if (saved) {
      add('Give your agent only TASK.md.');
      add('Save its JSON as reply.json in the same folder.');
      add('');
      add(base, 'label');
      add('search-review/' + files.spec.name + '/', 'label');
      add('');
      add(version === 1 ? 'Original order · v1' : 'No agent started here.');
      actions.push('g Check reply.json', 'e Example reply');
    } else {
      add('2 cases · 4 products · v2');
      add('');
      add('Fix the pink lights result.');
      add('Keep the sewing machine.');
      add('');
      add('Save the queries, product options and reply format. The answer key stays here.');
      add('Only you share the task.');
      actions.push('Enter save locally', 'e Example reply');
    }
    for (const line of notice.split('\n')) if (line) add(line, 'label');
    actions.push(version === 1 ? '2 Current task' : prior ? '1 Prior task' : 'Offline · No uploads');
  }
  return h(Box, {width, height, flexDirection:'column', overflow:'hidden'},
    rows.slice(0, height - actions.length).map(({text, kind}, key) =>
      h(Text, {key, bold:kind === 'title', color:kind === 'label' ? accent : undefined,
        dimColor:kind === 'muted', wrap:'truncate-end'}, text || ' ')),
    h(Box, {marginTop:'auto', flexDirection:'column'}, actions.map((text, key) =>
      h(Text, {key, color:accent, wrap:'truncate-end'}, text))));
}
