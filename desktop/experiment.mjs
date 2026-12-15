import {randomUUID} from 'node:crypto';
import {join} from 'node:path';
import React, {useCallback, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, useInput, usePaste, useStdout} from 'ink';
import {pythonJob, root, runtime, visibleText} from './job-client.mjs';
import {canResume, experimentView, hostedOffer, reviewLiveResume} from './experiment-view.mjs';

export {experimentResult} from './experiment-view.mjs';

const h = React.createElement;
const accent = '#89c7b6';
const styles = {
  accent: {color: accent, bold: true}, title: {bold: true}, quiet: {dimColor: true},
  selected: {color: 'black', backgroundColor: accent, bold: true}, warning: {color: '#ffba80'},
};
const command = (...args) => runtime(['experiment', ...args]);
const showOriginal = id => command('show', id, '--explain');
const evidencePages = new Set(['grid', 'pair', 'details', 'source', 'attempts', 'grade-review']);
const editing = page => page === 'path' || page === 'answer-path';
const credentialLike = /(?:sk-|glpat-|xox[baprs]-|github_pat_|gh[pousr]_)[\w-]{8,}/i;
const listFailure = 'Could not read saved runs.';
const example = join(root, 'examples/experiments/sidework-experiment.yaml.example');
const token = () => randomUUID().replaceAll('-', '');

// Cancel only a saved-evidence read. The active controller, submissions and ordinary jobs keep their own lifetimes.
function useEvidenceReader(active, page, selected, rule) {
  const reader = useRef(null);
  useLayoutEffect(() => () => reader.current?.abort(), [active, page, selected, rule]);
  return useCallback(async (id, {previewGrade = false, previewRule, savedRule = rule} = {}) => {
    reader.current?.abort();
    const request = new AbortController();
    reader.current = request;
    try {
      const signal = AbortSignal.any([request.signal, AbortSignal.timeout(2500)]);
      const args = id ? ['experiment', previewGrade ? 'preview-regrade' : 'show', id] : ['experiment', 'list'];
      if (previewGrade && previewRule) args.push('--rule', previewRule);
      if (id && !previewGrade) args.push(...(savedRule ? ['--grade', savedRule] : ['--explain']));
      const data = await pythonJob('runtime/sidework.py', args, '', signal);
      signal.throwIfAborted();
      if (id && (previewGrade ? data.run : data.id) !== id) throw new Error('Unexpected run');
      return data;
    } finally {
      if (reader.current === request) reader.current = null;
    }
  }, [rule]);
}

export function experimentHelp() {
  return 'Esc Back';
}

function pathText(raw) {
  const value = raw.trim().replace(/^(['"])(.*)\1$/, '$2').replaceAll('\\ ', ' ');
  if (value.length > 2048 || /[\p{Cc}\p{Cf}]/u.test(value) || credentialLike.test(value)) return '';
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
  const [handoff, setHandoff] = useState(null);
  const [expectedExport, setExpectedExport] = useState(null);
  const [rule, setRule] = useState(null);
  const [grade, setGrade] = useState(null);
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

  const readEvidence = useEvidenceReader(active, page, selected, rule);
  const dailyRule = run?.daily?.rule;
  const previewRule = grade?.rule === dailyRule ? dailyRule : undefined;

  function ignoreRestOfBatch() {
    leaving.current = true;
    queueMicrotask(() => { leaving.current = !activeNow.current; });
  }

  function go(next) {
    ignoreRestOfBatch();
    onEditingChange(editing(next));
    reviewed.current = next === 'authorize' ? plan?.key : next === 'restart' ? run?.cursor : null;
    // An explicit inspection must read again, even when a periodic read is in flight.
    if (run?.finished_at && evidencePages.has(page) && evidencePages.has(next)) setRechecking(true);
    if (next === 'home') {
      setRun(null);
      setRule(null);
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
      setPage(page => page === 'authorize' ? 'preview' : ['restart', 'cancel', 'grade-review'].includes(page) ? 'grid' : page);
    }
  }, [active, onBadge]);

  // The foreground controller owns its deadline. Expiry revokes the visible action as well.
  const offer = plan?.inference && plan.availability?.ready ? plan.availability : null;
  useEffect(() => {
    if (!offer) return;
    const timer = setTimeout(() => {
      reviewed.current = null;
      setPlan(current => current?.availability === offer ? {...current, availability: {ready: false}} : current);
      setPage(current => current === 'authorize' ? 'preview' : current);
    }, Math.max(0, offer.expires * 1000 - Date.now() + 1));
    return () => clearTimeout(timer);
  }, [offer]);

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
        const next = await showOriginal(visibleRun);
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
        if (page === 'grade-review') setPage('grid');
        setRun(previous => previous === watched ? {id: watched.id, status: 'damaged'} : previous);
      }
    }
    async function verify() {
      try {
        if (page === 'grade-review' && !grade.unavailable) {
          const latest = await readEvidence(watched.id, {previewGrade: true, previewRule});
          if (stopped) return;
          if (latest.digest !== grade.digest || latest.saved !== grade.saved) return withhold();
          timer = setTimeout(verify, 1500);
          return;
        }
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
  }, [active, busy, rechecking, watched, page, grade, previewRule, readingHistory, checkingSelection, readEvidence]);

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
      setPlan({...value, key: token(), exportKey: token()});
      setHandoff(null);
      go('preview');
    });
  }

  function open(record) {
    setPlan(null);
    setRule(null);
    setRun(record);
    setSelected(record.id);
    setIndex(0);
    go('grid');
  }

  function files() {
    if (!plan.inference) return go('files');
    perform('Checking proposed requests…', () => command('requests', plan.reads[0], '--digest', plan.digest),
      packets => {
        setPlan({...plan, packets});
        go('files');
      }, reason => {
        go('stale');
        setNotice(reason);
      });
  }

  function disarm(destination) {
    reviewed.current = null;
    const close = message => {
      setPlan({...plan, availability: {ready: false}});
      go(destination);
      setNotice(message);
    };
    perform('Disarming…', () => command('disarm', offer.approval, '--digest', plan.digest),
      () => close('Offer disarmed.'),
      () => close('Check controller status.'), {canLeave: false});
  }

  function confirm() {
    if (plan.inference && !hostedOffer(plan)) return;
    perform('Saving this run…', async () => {
      const approval = plan.inference ? ['--approve-openai', plan.availability.approval]
        : plan.spec.compute.backend === 'archil-exec' ? ['--approve-live', plan.availability.approval] : [];
      const request = await command('confirm', plan.reads[0], '--digest', plan.digest, '--key', plan.key, ...approval);
      return showOriginal(request.id);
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

  function exportTask() {
    perform('Saving a task…', () => command('export', plan.reads[0], '--digest', plan.digest, '--key', plan.exportKey),
      result => {
        setHandoff(result);
        setPlan(current => ({...current, exportKey: token()}));
        go('exported');
      }, reason => {
        go(reason.startsWith('Inputs changed') ? 'stale' : 'preview');
        setNotice(reason);
      }, {canLeave: false});
  }

  function reviewAnswers(file) {
    if (!file) return setNotice('Paste one local JSON path.');
    perform('Checking returned answers…', () => command('preview-import', plan.reads[0], file), value => {
      if (expectedExport && expectedExport !== value.exchange.run) {
        setNotice('For a different export.');
        return;
      }
      setHandoff({...value, key: token(), file});
      go('import');
    });
  }

  function acceptAnswers() {
    perform('Saving returned answers…', async () => {
      const request = await command('import', plan.reads[0], handoff.file,
        '--digest', handoff.digest, '--key', handoff.key);
      return showOriginal(request.id);
    }, record => {
      if (record.finished_at && !activeNow.current) onBadge(true);
      open(record);
    }, reason => {
      // A lost acknowledgement can mean a finished import. Never create another job in response.
      if (reason.startsWith('Inputs changed') || reason.startsWith('Task folder has reserved files')) {
        go('answer-path');
        setNotice(reason);
      } else {
        go('home');
        setNotice('Check saved runs. ' + reason);
      }
    }, {canLeave: false});
  }

  function reviewGrade(target) {
    ignoreRestOfBatch();
    perform('Checking original outputs…', () => readEvidence(run.id, {previewGrade: true, previewRule: target}), result => {
      setGrade(result);
      go('grade-review');
    }, reason => {
      // A damaged sidecar must not strand its intact sibling or offer the previous action.
      if (dailyRule && reason.includes('linked grade')) {
        setGrade({unavailable: true, rule: target || 'refund-numbers-v1'});
        go('grade-review');
        return;
      }
      setPage('grid');
      setNotice(reason);
      if (!reason.includes('linked grade')) setRechecking(true);
    });
  }

  function changeGrade() {
    const action = grade.saved ? () => readEvidence(run.id, {savedRule: grade.rule})
      : () => command('regrade', run.id, '--digest', grade.digest, ...(previewRule ? ['--rule', previewRule] : []));
    perform('Checking saved work…', action, result => {
      setRule(result.grade.rule);
      setRun(result);
      go('grid');
    }, reason => {
      go('grid');
      setNotice(reason);
    }, {canLeave: grade.saved});
  }

  function originalGrade() {
    go('grid');
    setRule(null);
    setRechecking(true);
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
    if (offer && ['authorize', 'preview', 'stale'].includes(page)) {
      return disarm(page === 'authorize' ? 'preview' : 'home');
    }
    if (page === 'grid' && rule) return originalGrade();
    const destination = {'grade-review': 'grid', export: 'preview', exported: 'preview', 'answer-path': 'preview',
      import: 'answer-path', authorize: 'preview', files: 'preview', details: 'grid', cancel: 'grid', restart: 'grid', pair: 'grid', attempts: 'pair', source: 'pair'};
    go(destination[page] || 'home');
  }

  function paste(text) {
    if (!active || leaving.current || canHandleInput?.() === false || pending.current) return;
    ignoreRestOfBatch();
    if (page !== 'home' && !editing(page)) return;
    const file = pathText(text);
    go(page === 'answer-path' ? page : 'path');
    setPath(file);
    if (!file) setNotice(page === 'answer-path' ? 'Paste one local JSON path.' : 'Paste one local YAML path.');
  }

  const opening = page === 'home' && selected && busy;
  const view = experimentView({page: opening ? 'checking' : page, history, selected, checkingSelection,
    path, plan, handoff, grade, rule, run, index, width, height, scroll, notice, busy: opening ? '' : busy, resized});
  usePaste(paste, {isActive: active});

  useInput((input, key) => {
    if (!active || leaving.current || canHandleInput?.() === false || key.eventType === 'release') return;
    if ((key.return || input === 'y' || (page === 'grid' && input === 'u')) && key.eventType === 'repeat') return;
    // Ink may deliver a second key before the next pane is mounted.
    if (key.tab || key.escape || (!editing(page) && input === 'q')) {
      if (key.tab && editing(page)) return;
      ignoreRestOfBatch();
      if (key.escape) back();
      return;
    }
    if (pending.current || page === 'checking') return;
    if (editing(page)) {
      if (key.return) {
        if (!editedPath.current) (page === 'answer-path' ? reviewAnswers : preview)(pathText(path));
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
          return next.length <= 2048 && !credentialLike.test(next) ? next : '';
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
    if (input === 'i' && ['preview', 'exported'].includes(page)) {
      setExpectedExport(page === 'exported' ? handoff.id : null);
      setPath('');
      go('answer-path');
      return;
    }
    if (page === 'export' && key.return) return exportTask();
    if (page === 'import' && key.return) return acceptAnswers();
    if (page === 'grade-review') {
      if (key.return) return grade.unavailable ? reviewGrade(previewRule) : changeGrade();
      if (dailyRule && (key.leftArrow || key.rightArrow)) {
        ignoreRestOfBatch();
        if (key.rightArrow && !previewRule) return reviewGrade(dailyRule);
        if (key.leftArrow && previewRule) return reviewGrade();
        return;
      }
    }
    if (page === 'stale') {
      if (input === 'r') {
        ignoreRestOfBatch();
        preview(plan.reads[0]);
      }
    } else if (page === 'preview') {
      if (!plan.inference && plan.spec.compute.backend === 'local' && (key.return || /^\r{2,}$/.test(input))) confirm();
      if (key.return && (hostedOffer(plan) || (plan.spec.compute.backend === 'archil-exec' && plan.availability?.ready))) {
        go('authorize');
      }
      if (plan.inference && input === 'r') preview(plan.reads[0]);
      if (input === 'd') files();
      if (input === 'x') go('export');
    } else if (page === 'authorize') {
      if (input === 'y' && !key.shift && mayPay && reviewed.current === plan.key && plan.availability?.ready) {
        ignoreRestOfBatch();
        confirm();
      }
    } else if (page === 'restart') {
      if (input === 'y' && !key.shift && mayPay && reviewed.current === run.cursor && needsReview) resume();
    } else if (page === 'grid') {
      if (rule && input === 'o') return originalGrade();
      if (run.status === 'damaged') {
        if (key.return) perform('Checking saved files…', () => readEvidence(run.id), setRun);
        return;
      }
      if (key.return) go('pair');
      else if (input === 'd') go('details');
      else if (!rule && run.finished_at && run.graded && input === 'g') reviewGrade();
      else if (!rule && run.finished_at && input === 'r') preview(run.manifest.reads[0]);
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
