import {randomUUID} from 'node:crypto';
import {join} from 'node:path';
import React, {useCallback, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, useInput, usePaste, useStdout} from 'ink';
import {pythonJob, root, runtime, visibleText} from './job-client.mjs';
import {canResume, experimentView, reviewLiveResume} from './experiment-view.mjs';

export {experimentResult} from './experiment-view.mjs';

const h = React.createElement;
const accent = '#89c7b6';
const styles = {
  accent: {color: accent, bold: true}, title: {bold: true}, quiet: {dimColor: true},
  selected: {color: 'black', backgroundColor: accent, bold: true}, warning: {color: '#ffba80'},
};
const command = (...args) => runtime(['experiment', ...args]);
const evidencePages = new Set(['grid', 'pair', 'details', 'source', 'attempts']);
const listFailure = 'Could not read saved runs.';
const example = join(root, 'examples/experiments/sidework-experiment.yaml.example');
const token = () => randomUUID().replaceAll('-', '');

// Cancel only a saved-evidence read. The active controller, submissions and ordinary jobs keep their own lifetimes.
function useEvidenceReader(active, page, selected) {
  const reader = useRef(null);
  useLayoutEffect(() => () => reader.current?.abort(), [active, page, selected]);
  return useCallback(async id => {
    reader.current?.abort();
    const request = new AbortController();
    reader.current = request;
    try {
      const signal = AbortSignal.any([request.signal, AbortSignal.timeout(2500)]);
      const args = id ? ['experiment', 'show', id] : ['experiment', 'list'];
      const data = await pythonJob('runtime/sidework.py', args, '', signal);
      signal.throwIfAborted();
      if (id && data.id !== id) throw new Error('Unexpected run');
      return data;
    } finally {
      if (reader.current === request) reader.current = null;
    }
  }, []);
}

export function experimentHelp() {
  return 'Esc Back';
}

function pathText(raw) {
  const value = raw.trim().replace(/^(['"])(.*)\1$/, '$2').replaceAll('\\ ', ' ');
  if (value.length > 2048 || /[\p{Cc}\p{Cf}]|(?:sk-|ghp_)[\w-]{8,}/u.test(value)) return '';
  return value;
}

function line({text, role}, key) {
  return h(Text, {key, ...styles[role], wrap: 'truncate-end'}, text || ' ');
}

export function Experiment({active, width, height, onClose, onEditingChange, onBadge, canHandleInput}) {
  const [requestedPage, setPage] = useState('home');
  const [history, setHistory] = useState(null);
  const [selected, setSelected] = useState(null);
  const [checkingSelection, setCheckingSelection] = useState(false);
  const [path, setPath] = useState('');
  const [plan, setPlan] = useState(null);
  const [run, setRun] = useState(null);
  const [index, setIndex] = useState(0);
  const [scroll, setScroll] = useState(0);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState('');
  const [rechecking, setRechecking] = useState(false);
  const pending = useRef(null);
  const leaving = useRef(false);
  const editedPath = useRef(false);
  const activeNow = useRef(active);
  const announced = useRef('');
  const visibleRun = run?.id;
  const {stdout} = useStdout();
  const drawnSize = [stdout.columns, stdout.rows];
  const reviewed = useRef(null);
  const [resizedRun, setResizedRun] = useState(null);
  const resized = resizedRun === visibleRun;
  const needsReview = reviewLiveResume(run, resized);
  // A background check can invalidate the open prompt. Route keys to the visible screen.
  const canCancel = run && !run.finished_at && !['damaged', 'publishing'].includes(run.status);
  const stalePrompt = (requestedPage === 'cancel' && !canCancel)
    || (requestedPage === 'restart' && !needsReview);
  const page = active && rechecking && visibleRun ? 'checking'
    : run?.status === 'damaged' || stalePrompt ? 'grid' : requestedPage;

  const readEvidence = useEvidenceReader(active, page, selected);

  function ignoreRestOfBatch() {
    leaving.current = true;
    queueMicrotask(() => { leaving.current = !activeNow.current; });
  }

  function go(next) {
    ignoreRestOfBatch();
    onEditingChange(next === 'path');
    reviewed.current = next === 'authorize' ? plan?.key : next === 'restart' ? run?.cursor : null;
    // An explicit inspection must read again, even when a periodic read is in flight.
    if (run?.finished_at && evidencePages.has(page) && evidencePages.has(next)) setRechecking(true);
    if (next === 'home') {
      setRun(null);
      setHistory(null);
    }
    setCheckingSelection(false);
    setPage(next);
    setScroll(0);
    setNotice('');
  }

  useLayoutEffect(() => {
    // Repaired evidence may restore reading position, never an invalidated action.
    if (stalePrompt) {
      reviewed.current = null;
      setPage('grid');
      setScroll(0);
    }
  }, [stalePrompt]);

  useLayoutEffect(() => {
    const resize = () => {
      reviewed.current = null;
      // A held key can arrive as plain input on older terminals. Require a different key after resize.
      setResizedRun(visibleRun);
      setPage(current => current === 'authorize' ? 'preview' : current === 'restart' ? 'grid' : current);
    };
    stdout.on('resize', resize);
    return () => stdout.off('resize', resize);
  }, [stdout, visibleRun]);

  useLayoutEffect(() => {
    leaving.current = !active;
    activeNow.current = active;
    if (active) onBadge(false);
    else {
      // Invalidate before painting the first frame on return, including a selected history card.
      if (pending.current?.canLeave) {
        pending.current = null;
        setBusy('');
      }
      setHistory(null);
      setCheckingSelection(false);
      setRechecking(true);
      setPage(page => page === 'authorize' ? 'preview' : ['restart', 'cancel'].includes(page) ? 'grid' : page);
    }
  }, [active, onBadge]);

  useEffect(() => {
    if (!active || page !== 'home') return;
    let stopped = false;
    readEvidence().then(items => {
      if (stopped || !activeNow.current) return;
      setHistory(items);
      setNotice(current => current === listFailure ? '' : current);
      setSelected(id => items.some(r => r.id === id) ? id : null);
    }).catch(() => {
      if (!stopped) {
        setHistory([]);
        setSelected(null);
        setNotice(listFailure);
      }
    });
    return () => { stopped = true; };
  }, [page, active, readEvidence]);

  useEffect(() => {
    if (!active || !rechecking) return;
    if (!visibleRun) {
      setRechecking(false);
      return;
    }
    let stopped = false;
    readEvidence(visibleRun).then(record => {
      if (stopped || !activeNow.current) return;
      setRun(record);
      setNotice('');
    }).catch(() => {
      if (stopped || !activeNow.current) return;
      setRun({id: visibleRun, status: 'damaged'});
      setNotice('Could not reopen this run.');
    }).finally(() => {
      if (!stopped && activeNow.current) setRechecking(false);
    });
    return () => { stopped = true; };
  }, [active, rechecking, visibleRun, readEvidence]);

  useEffect(() => {
    if (!visibleRun || run.finished_at || run.status === 'damaged' || (active && rechecking)) return;
    let stopped = false;
    let timer;
    async function refresh() {
      try {
        const next = await command('show', visibleRun);
        if (stopped) return;
        setRun(prev => prev?.id === visibleRun && (next.cursor >= prev.cursor || next.status === 'damaged') ? next : prev);
        setNotice('');
        if (next.finished_at || next.status === 'interrupted') {
          const delivery = next.id + '-' + next.cursor;
          if (!activeNow.current && announced.current !== delivery) onBadge(true);
          announced.current = delivery;
        }
        if (next.finished_at || next.status === 'damaged') return;
      } catch {
        if (!stopped) setNotice('Update unavailable. Showing last known state.');
      }
      if (!stopped) timer = setTimeout(refresh, 750);
    }
    timer = setTimeout(refresh, 200);
    return () => { stopped = true; clearTimeout(timer); };
  }, [visibleRun, run?.finished_at, run?.status === 'damaged', onBadge, active, rechecking]);

  // Only re-read the finished record on screen. Never scan the full history on a timer.
  const readingHistory = page === 'home';
  const watched = readingHistory ? history?.find(item => item.id === selected)
    : evidencePages.has(page) ? run : null;
  useLayoutEffect(() => {
    if (!active || busy || rechecking || !watched?.finished_at || watched.status === 'damaged') return;
    let stopped = false;
    let timer;
    function withhold() {
      if (stopped) return;
      stopped = true;
      clearTimeout(timer);
      if (readingHistory) {
        setCheckingSelection(false);
        setHistory(items => items?.map(item => item === watched
          ? {...item, status: 'damaged', graded: 0, passed: 0} : item));
      } else {
        setRun(previous => previous === watched ? {id: watched.id, status: 'damaged'} : previous);
      }
    }
    async function verify() {
      try {
        const result = await readEvidence(watched.id);
        if (stopped) return;
        if (['cursor', 'finished_at', 'status', 'graded', 'passed'].some(k => result[k] !== watched[k])) {
          withhold();
          return;
        }
        if (checkingSelection) setCheckingSelection(false);
        else timer = setTimeout(verify, 1500);
      } catch {
        withhold();
      }
    }
    if (checkingSelection) verify();
    else timer = setTimeout(verify, 1500);
    return () => { stopped = true; clearTimeout(timer); };
  }, [active, busy, rechecking, watched, readingHistory, checkingSelection, readEvidence]);

  async function perform(message, task, success, onError, {canLeave = true} = {}) {
    if (pending.current) return;
    const ticket = {canLeave};
    pending.current = ticket;
    setBusy(message);
    setNotice('');
    try {
      const result = await task();
      if (ticket === pending.current) success(result);
    } catch (error) {
      if (ticket !== pending.current) return;
      const safe = visibleText(error.message);
      let reason;
      try {
        reason = visibleText(JSON.parse(safe).error) || 'Check the experiment runtime.';
      } catch {
        reason = 'Unable to read the experiment. Check the runtime.';
      }
      if (onError) onError(reason);
      else setNotice(reason);
    } finally {
      if (ticket === pending.current) {
        pending.current = null;
        setBusy('');
      }
    }
  }

  function preview(file) {
    if (!file) {
      setNotice('Paste one local YAML path.');
      return;
    }
    perform('Reading local inputs…', () => command('preview', file), value => {
      setPlan({...value, key: token()});
      go('preview');
    });
  }

  function open(record) {
    setRun(record);
    setSelected(record.id);
    setIndex(0);
    go('grid');
  }

  function confirm() {
    perform('Saving this run…', async () => {
      const approval = plan.spec.compute.backend === 'archil-exec' ? ['--approve-live', plan.availability.approval] : [];
      const request = await command('confirm', plan.reads[0], '--digest', plan.digest, '--key', plan.key, ...approval);
      return command('show', request.id);
    }, record => {
      if (record.finished_at && !activeNow.current) onBadge(true);
      open(record);
    }, reason => {
      if (/^(Inputs|Reservation) changed\./.test(reason)) {
        go('stale');
        return;
      }
      // A launch may have succeeded even when the reply was lost.
      go('home');
      setNotice('Check saved runs. ' + reason);
    }, {canLeave: false});
  }

  function resume() {
    ignoreRestOfBatch();
    const observed = run.status + ':' + run.cursor;
    perform('Checking saved work…', () => command('resume', run.id, '--if-current', observed), () => go('grid'), reason => {
      go('grid');
      setNotice(reason);
    }, {canLeave: false});
  }

  function back() {
    if (pending.current?.canLeave === false) return;
    pending.current = null;
    setBusy('');
    if (page === 'home') return onClose();
    const destination = {authorize: 'preview', files: 'preview', details: 'grid', cancel: 'grid', restart: 'grid', pair: 'grid', attempts: 'pair', source: 'pair'};
    go(destination[page] || 'home');
  }

  function paste(text) {
    if (!active || leaving.current || canHandleInput?.() === false || pending.current) return;
    ignoreRestOfBatch();
    if (!['home', 'path'].includes(page)) return;
    const file = pathText(text);
    go('path');
    setPath(file);
    if (!file) setNotice('Paste one local YAML path.');
  }

  const opening = page === 'home' && selected && busy;
  const view = experimentView({page: opening ? 'checking' : page, history, selected, checkingSelection,
    path, plan, run, index, width, height, scroll, notice, busy: opening ? '' : busy, resized});
  usePaste(paste, {isActive: active});

  useInput((input, key) => {
    if (!active || leaving.current || canHandleInput?.() === false || key.eventType === 'release') return;
    if ((key.return || input === 'y' || (page === 'grid' && input === 'u')) && key.eventType === 'repeat') return;
    // Ink may deliver a second key before the next pane is mounted.
    if (key.tab || key.escape || (page !== 'path' && input === 'q')) {
      if (key.tab && page === 'path') return;
      ignoreRestOfBatch();
      if (key.escape) back();
      return;
    }
    if (pending.current || page === 'checking') return;
    if (page === 'path') {
      if (key.return) {
        if (!editedPath.current) preview(pathText(path));
        return;
      }
      // Keep every typed character but require a fresh Enter after editing the path.
      if (!editedPath.current) {
        editedPath.current = true;
        queueMicrotask(() => { editedPath.current = false; });
      }
      if (key.backspace || key.delete) setPath(v => Array.from(v).slice(0, -1).join(''));
      else if (key.ctrl && input === 'u') setPath('');
      else if (!key.ctrl && !key.meta && input && !/[\p{Cc}\p{Cf}]/u.test(input)) {
        setPath(previous => {
          const next = previous + input;
          return next.length <= 2048 && !/(?:sk-|ghp_)[\w-]{8,}/.test(next) ? next : '';
        });
      }
      return;
    }
    if (key.ctrl || key.meta) return;
    const sameSize = drawnSize[0] === stdout.columns && drawnSize[1] === stdout.rows;
    const mayPay = view.paidReady && sameSize;
    const delta = key.upArrow || input === 'k' ? -1 : key.downArrow || input === 'j' ? 1 : 0;
    if (page === 'home') {
      if (!history) return;
      if (delta) {
        ignoreRestOfBatch();
        const ids = [null, ...history.map(r => r.id)];
        const next = ids[Math.min(ids.length - 1, Math.max(0, ids.indexOf(selected) + delta))];
        if (next !== selected) {
          const item = history.find(row => row.id === next);
          setCheckingSelection(Boolean(item?.finished_at && item.status !== 'damaged'));
          setSelected(next);
        }
      } else if (input === 'n' || (!selected && key.return)) {
        setPath('');
        go('path');
      } else if (!selected && input === 'e') preview(example);
      else if (selected && key.return) {
        perform('Opening evidence…', () => readEvidence(selected), open,
          () => open({id: selected, status: 'damaged'}));
      }
      return;
    }
    if (page === 'stale') {
      if (input === 'r') {
        ignoreRestOfBatch();
        preview(plan.reads[0]);
      }
    } else if (page === 'preview') {
      if (!plan.inference && plan.spec.compute.backend === 'local' && (key.return || /^\r{2,}$/.test(input))) confirm();
      if (plan.spec.compute.backend === 'archil-exec' && plan.availability?.ready && key.return) go('authorize');
      if (input === 'd') go('files');
    } else if (page === 'authorize') {
      if (input === 'y' && !key.shift && mayPay && reviewed.current === plan.key && plan.availability?.ready) {
        ignoreRestOfBatch();
        confirm();
      }
    } else if (page === 'restart') {
      if (input === 'y' && !key.shift && mayPay && reviewed.current === run.cursor && needsReview) resume();
    } else if (page === 'grid') {
      if (run.status === 'damaged') {
        if (key.return) perform('Checking saved files…', () => readEvidence(run.id), setRun);
        return;
      }
      if (key.return) go('pair');
      else if (input === 'd') go('details');
      else if (run.finished_at && input === 'r') preview(run.manifest.reads[0]);
      else if (canCancel && input === 'x') go('cancel');
      else if (canResume(run) && input === 'u') {
        if (needsReview) go('restart');
        else if (run.backend !== 'archil-exec' || run.status === 'publishing' || run.cancel_requested || mayPay) resume();
      }
      else if (delta) {
        ignoreRestOfBatch();
        setIndex(i => Math.max(0, Math.min(run.cases.length - 1, i + delta)));
      }
      return;
    } else if (page === 'cancel' && input === 'y') {
      perform('Stopping queued work…', () => command('cancel', run.id), () => go('grid'));
    } else if (page === 'pair') {
      if (input === 's') go('source');
      if (input === 'a') go('attempts');
    }
    if (delta) setScroll(s => Math.min(view.last, Math.max(0, s + delta)));
    if (key.home) setScroll(0);
    if (key.end) setScroll(view.last);
  }, {isActive: active});

  if (!active) return null;
  return h(Box, {width, height, overflow: 'hidden', flexDirection: 'column'},
    view.rows.map(line),
    h(Box, {marginTop: 'auto', flexDirection: 'column'}, view.footer.map(line)));
}
