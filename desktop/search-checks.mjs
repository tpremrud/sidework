import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, useInput, usePaste} from 'ink';
import {pairFor, pairView, verifyPair} from './search-checks-pair.mjs';
import {sha} from './search-review-data.mjs';
import {listChecks, openCheck, SelectionChanged} from './search-checks-data.mjs';
import {middleText, rowText, wrapParagraph} from './text.mjs';

export {hasChecks} from './search-checks-data.mjs';
export const checksEntry = {id:'search-checks', kind:'search-checks', headline:'My search checks', action:'Review local sets'};

const h = React.createElement;
const accent = '#89c7b6';
const labels = {
  lost:'Lost', gained:'Gained', stayed_right:'Right twice', both_wrong:'Wrong twice',
  fixed_loss:'Fixed loss', lost_win:'Lost win', new_regression:'New regression',
  corrected_other:'Other fix', still_right:'Still right', wrong:'Wrong', missing:'Missing',
};

function title(item, width) {
  return middleText(item.unavailable ? 'Unavailable' : item.name, width - 11) + ' · ' + item.run_id.slice(0, 8);
}

function context({run, other, index, pinned}) {
  const {candidate, rows, candidates} = run;
  const row = rows[index];
  const result = candidate?.rows.find(item => item.id === row.id);
  const next = candidates[candidate?.version ?? 0];
  const canPin = !candidate && (pinned === index || (pinned < 0 && row.outcome === 'gained'));
  const win = pinned >= 0 ? pinned : rows.findIndex(item => item.outcome === 'gained');
  // Move by verified row ID. Wrapping skips the current case and never changes the grade.
  let loss = -1, difference = -1;
  if (candidate) {
    const byId = new Map(candidate.rows.map(item => [item.id, item.outcome]));
    const alternate = new Map(other?.candidate.rows.map(item => [item.id, item.outcome]));
    for (let step = 1; step < rows.length; step++) {
      const pos = (index + step) % rows.length;
      const id = rows[pos].id;
      const outcome = byId.get(id);
      if (loss < 0 && ['lost_win', 'new_regression'].includes(outcome)) loss = pos;
      if (difference < 0 && other && alternate.get(id) !== outcome) difference = pos;
    }
  }
  return {row, result, next, canPin, win, loss, difference};
}

// For similar product IDs reveal the differing characters instead of three identical abbreviations.
function productLabels(products, width) {
  const values = [...new Set(products)];
  const labels = new Map(values.map(id => [id, middleText(id, width)]));
  if (new Set(labels.values()).size === values.length) return labels;
  const group = values.filter(id => values.some(other => id !== other && labels.get(id) === labels.get(other)));
  let at = 0;
  while (group.every(id => id[at] === group[0][at])) at++;
  const from = Math.max(0, at - Math.floor(width / 2));
  for (const id of group) labels.set(id, '…' + rowText(id.slice(from), width - 1));
  // A third ID can differ further along. Preserve equality even in this case.
  if (new Set(labels.values()).size !== values.length) {
    values.forEach((id, i) => labels.set(id, (i + 1) + ' ' + rowText(labels.get(id), width - 2)));
  }
  return labels;
}

function mode(run) {
  return run.rule === 'accepted' ? 'Accepted IDs' : 'Target IDs';
}

function checkHint(page, panel) {
  if (!page?.run) return '';
  if (!page.other) return 'Target IDs only';
  if (panel !== 'card') return mode(page.run);
  const {other} = page;
  const label = other.rule === 'accepted' ? 'Accepted' : 'Target';
  return 'a ' + label + ' ' + (other.candidate?.matched ?? other.after_matches) + '/' + other.total;
}

function card(add, page, width) {
  const {run, index, pinned} = page;
  const {candidate, counts, total} = run;
  const {row, result, next, canPin, win, loss, difference} = context(page);
  const products = productLabels([row.expected, row.after, result ? result.actual : row.before].filter(Boolean), width - 10);
  const value = (label, id) => add(label.padEnd(10) + (products.get(id) ?? '— Missing'));
  const newer = candidate && next ? 'New v' + next.version : '';
  const suffix = page.other ? ' · ' + mode(run) : newer ? ' · V' + next.version + ' available' : '';
  add(middleText(run.name, width - suffix.length) + suffix, 'title');
  if (!candidate) {
    add('After · ' + run.after_matches + '/' + total + ' match this set', 'label');
    add(run.before_matches + '/' + total + ' before');
    add(counts.lost + ' lost · ' + counts.gained + ' gained');
    add(counts.stayed_right + ' right twice  ' + counts.both_wrong + ' wrong twice');
  } else {
    const c = candidate.counts;
    add('V' + candidate.version + ' · ' + candidate.matched + '/' + total + ' match this set', 'label');
    add(c.missing ? 'Incomplete · ' + (total - c.missing) + ' of ' + total
      : total + ' returned · ' + (total - candidate.matched) + ' wrong');
    add('Losses fixed ' + c.fixed_loss + ' · Wins lost ' + c.lost_win);
    add('New losses ' + c.new_regression + ' · Missing ' + c.missing);
  }
  const outcome = '› ' + (index + 1) + '/' + total + ' · ' + labels[(result ?? row).outcome];
  const alt = result && row.alternatives?.includes(result.actual);
  add(alt && outcome.length + 6 <= width ? outcome + ' · Alt' : outcome, 'selected');
  add(rowText(row.query, width), 'title');
  value('Expected', row.expected);
  if (!result) value('Before', row.before);
  value('After', row.after);
  if (result) value('Actual', result.actual);
  if (pinned >= 0) {
    const original = run.rows[pinned];
    const checked = candidate?.rows.find(item => item.id === original.id);
    add('Pinned #' + (pinned + 1) + ' · ' + labels[(checked ?? original).outcome], 'label');
  } else add(win >= 0 ? 'No pinned win' : 'No gain to pin', 'muted');
  if (width >= 70 && page.tall) {
    add('');
    add('Case ID · ' + middleText(row.id, width - 10));
    if (candidate) add('Compared with After. Missing replies stay in the denominator.', 'muted');
    else if (!page.other) add('A match means the first result equals your expected ID.', 'muted');
    if (page.other) {
      add('Target IDs require the expected product. Accepted IDs also allow your saved alternatives.', 'muted');
      if (row.alternatives?.length) add('Also accepted · ' + rowText(row.alternatives.join(', '), width - 16));
    } else add('Other products may also be relevant.', 'muted');
    if (pinned >= 0) add('Protected query · ' + rowText(run.rows[pinned].query, width - 18));
  }
  const pinKey = canPin ? (pinned === index ? 'p Unpin' : 'p Pin win')
    : win >= 0 && win !== index ? (pinned >= 0 ? 'w See pin' : 'w First win') : '';
  const switchKey = page.other && newer ? 'c ' + newer : next ? 'c Candidate ' + next.version : candidate ? 'c Original' : '';
  const both = difference >= 0 && loss >= 0;
  const move = difference >= 0 ? '↑↓ Enter inspect · d Rule diff'
    : loss >= 0 ? '↑↓ Enter inspect · n Loss' : '↑↓ case · Enter inspect';
  const protect = both && pinKey ? (pinned >= 0 ? 'w Pinned' : 'w Win') : pinKey;
  const choices = [protect, switchKey, both ? 'n Loss' : ''].filter(Boolean).join(' · ');
  return [move, choices, 'i Files · r Refresh · m Sets'];
}

function detail(add, page) {
  const {run, index, pinned} = page;
  const {row, result} = context(page);
  add(labels[(result ?? row).outcome] + (index === pinned ? ' · Pinned' : ''), 'title');
  add(row.query);
  add('Expected · ' + row.expected, 'label');
  add('Before · ' + row.before);
  add('After · ' + row.after);
  if (result) {
    add('Candidate ' + run.candidate.version, 'title');
    add(result.actual === null ? 'Missing · No reply for this ID' : 'Actual · ' + result.actual);
    if (row.alternatives?.includes(result.actual)) {
      add(run.rule === 'accepted' ? 'Approved alternative' : 'Approved under Accepted IDs', 'label');
    }
    add('Compared with After.');
  }
  add('Case ID · ' + row.id);
  if (row.alternatives?.length) add('Also accepted · ' + row.alternatives.join(', '));
  add('Set · ' + run.name);
  add(run.rule === 'accepted' ? 'Match the expected ID or one of the alternatives approved at import.'
    : 'This checks the exact first ID. A different product may also be relevant.', 'muted');
}

function files(add, {run}) {
  add('Your local files', 'title');
  add('Use the same SIDEWORK_DATA_DIR from the repo root.');
  add('python3 -IB runtime/search_checks.py', 'label');
  add('Append one command');
  add('export RUN_ID > task.json');
  add('check RUN_ID reply.json');
  add('Add --version 2 for a second candidate.');
  add('import set.jsonl --name Weekly');
  add('The task includes IDs, queries and a fingerprint. Review it before sharing. No automatic uploads.');
  add('Press r on the card after importing a reply. Use c to choose its result.');
  if (run.candidate) {
    add('Candidate · SHA-256', 'label');
    add(run.candidate.candidate_id);
    add('Assignment · SHA-256', 'label');
    add(run.candidate.assignment_sha256);
  }
  add('RUN_ID · ' + run.name, 'label');
  add(run.run_id);
}

export function SearchChecks({active, width, height, canHandleInput, deferInput, onClose, onCheckHint}) {
  const [loaded, setPage] = useState(null);
  const page = loaded?.width === width && loaded.height === height ? loaded : null;
  const [panel, setPanel] = useState('card');
  const [scroll, setScroll] = useState(0);
  const [cursor, setCursor] = useState(null);
  const target = useRef('auto');
  const retained = useRef(null);
  const pending = useRef(null);
  const batch = useRef(null);
  const short = width < 30 || height < 14;

  // Commit the footer with the card. Even a single stale frame could expose a withdrawn score.
  function display(result, view) {
    setPage(result && {...result, width, height});
    onCheckHint?.(result && {text:checkHint(result, view), width, height});
  }

  // Resolve an explicit run and candidate before showing any count or detail.
  function load(id, change = {}, quiet = false, view = panel, save = false) {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const {signal} = controller;
    target.current = id;
    if (!quiet) display(null);
    async function read() {
      if (!id || id === 'auto') {
        const items = await listChecks(signal);
        signal.throwIfAborted();
        if (!id || items.length !== 1 || items[0].unavailable) return {items};
        id = items[0].run_id;
        target.current = id;
      }
      const expected = retained.current?.id === id ? retained.current.revision : undefined;
      const result = await openCheck(id, signal, {expected, ...change});
      if (view === 'pair') result.pair = await verifyPair(result, signal, retained.current?.pair, save);
      return result;
    }
    read().then(result => {
      if (signal.aborted) return;
      if (result.items) {
        target.current = null;
        setCursor(last => last ?? result.items[0]?.run_id ?? null);
      } else {
        retained.current = {id:result.run.run_id, revision:result.revision, pair:result.pair};
      }
      display(result, view);
    }, error => {
      if (signal.aborted) return;
      display({failed:true, changed:error instanceof SelectionChanged, attempts:(page?.attempts ?? 0) + 1});
      setPanel('card');
      setScroll(0);
    });
  }
  useLayoutEffect(() => {
    if (active && !short) load(target.current);
    else display(null);
    return () => pending.current?.abort();
  }, [active, short, width, height]);
  useEffect(() => {
    if (!active || !page?.run) return;
    const prior = pending.current;
    const timer = setTimeout(() => {
      if (prior === pending.current && !prior.signal.aborted) load(page.run.run_id, {}, true);
    }, 1200);
    return () => clearTimeout(timer);
  }, [active, page]);

  const lines = [];
  const add = (value, kind) => {
    for (const text of wrapParagraph(value, width)) lines.push({text, kind});
  };
  let actions = [];
  const items = page?.items;
  const chosen = items?.findIndex(item => item.run_id === cursor);
  if (short) {
    add('My search checks', 'title');
    add('Enlarge pane to 34×18');
  } else if (!page) {
    add('Checking local files…');
  } else if (page.changed) {
    add('Selection changed', 'title');
    add('Refresh to open the saved case and version for this set.');
    actions = ['r Refresh · m Sets'];
  } else if (page.failed) {
    add('Checks unavailable', 'title');
    if (page.attempts > 1) add('Retry ' + (page.attempts - 1) + ' failed');
    add('Restore the saved files or close a second review, then retry.');
    actions = ['r Retry · m Sets'];
  } else if (items) {
    add('My search checks', 'title');
    if (!items.length) add('No saved sets.');
    if (chosen < 0 && cursor) add('Selection unavailable');
    const start = Math.max(0, chosen - height + 6);
    for (const item of items.slice(start, start + height - 4)) {
      const selected = item.run_id === cursor;
      add((selected ? '› ' : '  ') + title(item, width - 2), selected ? 'selected' : undefined);
    }
    actions = ['↑↓ set · Enter open', 'r Refresh'];
  } else if (panel === 'card') {
    actions = card(add, {...page, tall:height >= 20}, width);
  } else {
    if (panel === 'pair') actions = pairView(add, page.pair, labels);
    else if (panel === 'case') {
      detail(add, page);
      actions = [pairFor(page) ? '↑↓ Home/End · t Preview pair' : '↑↓ scroll · Home/End'];
    } else {
      files(add, page);
      actions = ['↑↓ scroll · Home/End'];
    }
  }
  const space = height - actions.length;
  const last = Math.max(0, lines.length - space);
  const start = Math.min(scroll, last);

  // Count even ignored modifiers, repeats, releases and paste events on either side of Enter.
  function noteInput() {
    if (!batch.current) {
      batch.current = {count:0};
      queueMicrotask(() => { batch.current = null; });
    }
    batch.current.count++;
    return batch.current;
  }
  usePaste(() => { noteInput(); deferInput(); }, {isActive:active && panel !== 'card'});
  useInput((input, key) => {
    const events = noteInput();
    if (!canHandleInput() || key.eventType === 'release' || key.meta || key.ctrl || key.tab) return;
    const step = key.upArrow || input === 'k' ? -1 : key.downArrow || input === 'j' ? 1 : 0;
    if (key.eventType === 'repeat' && !step) return;
    deferInput();
    if (key.escape) {
      if (panel === 'card' || short) return onClose();
      const back = panel === 'pair' ? 'case' : 'card';
      setPanel(back);
      setScroll(0);
      return load(target.current, {}, false, back);
    }
    if (short || !page) return;
    if (panel !== 'card') {
      const preview = panel === 'case' && input === 't' && pairFor(page);
      const save = panel === 'pair' && key.return && !page.pair.local && !page.pair.conflict;
      if ((preview || save) && !key.shift && !key.super && !key.hyper) {
        // An Enter sharing a terminal read with any other key cannot confirm a disclosure.
        queueMicrotask(() => {
          if (events.count !== 1 || pending.current?.signal.aborted) return;
          setPanel('pair');
          setScroll(0);
          load(target.current, {}, false, 'pair', save);
        });
        return;
      }
      if (key.home || key.end) setScroll(key.home ? 0 : last);
      const by = key.pageUp ? -space : key.pageDown ? space : step;
      if (by) setScroll(Math.max(0, Math.min(last, start + by)));
      return;
    }
    if (input === 'r') {
      if (page.changed) retained.current = null;
      return load(target.current);
    }
    if (input === 'm' && !items) {
      setCursor(page.run?.run_id ?? null);
      return load(null);
    }
    if (page.failed) return;
    if (items) {
      if (key.return && chosen >= 0) {
        retained.current = null;
        return load(cursor);
      }
      if (step && items.length) setCursor(items[Math.max(0, Math.min(items.length - 1, chosen + step))].run_id);
      return;
    }
    const {run, index, pinned} = page;
    const {row, next, canPin, win, loss, difference} = context(page);
    const refresh = change => load(run.run_id, change);
    if (key.return || input === 'i') {
      const view = key.return ? 'case' : 'files';
      setPanel(view);
      return load(run.run_id, {}, false, view);
    }
    if (input === 'a' && page.other) return refresh({rule:page.other.rule});
    if (input === 'n' && loss >= 0) return refresh({focus:sha(run.rows[loss].id)});
    if (input === 'd' && difference >= 0) return refresh({focus:sha(run.rows[difference].id)});
    if (input === 'c' && (next || run.candidate)) return refresh({candidate:next?.candidate_id ?? null});
    if (input === 'p' && canPin) return refresh({pin:index === pinned ? null : sha(row.id)});
    const at = input === 'w' ? win : key.home ? 0 : key.end ? run.total - 1
      : index + (key.pageUp ? -10 : key.pageDown ? 10 : step);
    if (at !== index && (input !== 'w' || win >= 0)) {
      const selected = run.rows[Math.max(0, Math.min(at, run.total - 1))];
      refresh({focus:sha(selected.id)});
    }
  }, {isActive:active});

  if (!active) return null;
  return h(Box, {width, height, flexDirection:'column', overflow:'hidden'},
    lines.slice(start, start + space).map(({text, kind}, key) =>
      h(Text, {key, bold:kind === 'title', color:kind === 'label' ? accent : kind === 'selected' ? 'black' : undefined,
        backgroundColor:kind === 'selected' ? accent : undefined, dimColor:kind === 'muted', wrap:'truncate-end'}, text || ' ')),
    h(Box, {marginTop:'auto', flexDirection:'column'}, actions.map((text, key) =>
      h(Text, {key, color:accent, wrap:'truncate-end'}, text || ' '))));
}
