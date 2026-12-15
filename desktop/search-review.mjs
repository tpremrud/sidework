import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, useInput} from 'ink';
import {visibleText} from './job-client.mjs';
import {diskDetail, diskInstalled, readDisk} from './search-review-disk.mjs';
import {AgentTask} from './search-review-task.mjs';
import {SavedStudy, studyInstalled} from './search-review-study.mjs';
import {wrapParagraph} from './text.mjs';
import {changeRule, checkReview, installed, lossId, openReview, ReviewUnavailable, saveChoice, winId} from './search-review-data.mjs';

const h = React.createElement;
const accent = '#89c7b6';
const styles = {
  title: {bold:true},
  label: {color:accent, bold:true},
  muted: {dimColor:true},
  selected: {color:'black', backgroundColor:accent, bold:true},
};
const labels = {E:'Exact', S:'Substitute', C:'Complement', I:'Irrelevant'};
const count = number => number.toLocaleString('en-US');
const mean = result => 'Mean nDCG@10 ' + result.mean.baseline.toFixed(4) + ' → ' + result.mean.attributes.toFixed(4);

export const searchEntry = installed
  ? {id:'search-review', kind:'search-review', headline:'Review search changes', action:'Check saved US results'}
  : null;

function breakdown(add, result) {
  const flagged = result.urgent_losses + result.reverse_gains;
  add(count(flagged) + ' flagged · ' + count(result.changed_first - flagged) + ' outside');
  add(count(result.urgent_losses) + ' losses · ' + count(result.reverse_gains) + ' gains', 'label');
}

function overview(add, {result, selection}, wide) {
  const {focus, pin} = selection;
  add(wide ? 'Ship the new search ranking?' : 'Ship? Two cases aren’t enough', 'title');
  add('Historical US · Amazon ESCI', 'muted');
  add(mean(result));
  add(count(result.changed_first) + ' of ' + count(result.queries) + ' #1s changed');
  add(result.rule === 'priority' ? 'Exact ↔ complement/irrelevant' : 'Exact ↔ irrelevant only', 'muted');
  breakdown(add, result);
  if (wide) add('');
  function row(id, text, change) {
    const selected = focus === id;
    add((selected ? '› ' : '') + text, selected ? 'selected' : 'title', selected ? 0 : 2);
    add(change, undefined, 2);
  }
  row(lossId, 'Loss · pink lights', 'LED strips → curtains');
  const movement = result.pin.in_filter ? 'Book → Viking Jade 20'
    : wide ? 'Book → Viking Jade 20 · Outside filter' : 'Book→machine  Outside filter';
  row(winId, 'Win · sewing machine' + (pin ? '  Pinned' : ''), movement);
  if (wide) {
    add('');
    add('Keeping the new order loses the lights. Rolling it back loses the machine.');
    add('Check both cases before deciding. These two examples cannot settle a release.', 'muted');
  }
}

function caseDetail(add, item, pin) {
  add(item.query, 'title');
  if (item.id === winId) add((pin ? 'Pinned · ' : '') + (item.in_filter ? 'In filter' : 'Outside filter'), 'muted');
  for (const [rank, product] of [['Old', item.before], ['New', item.after]]) {
    add(rank + ' #1 · ' + labels[product.label], 'label');
    add(product.title);
  }
  add('');
  add(item.id + ' · Amazon ESCI US', 'muted');
  add('Old #1 · Title only');
  add(item.before.product_id + ' · ' + item.before.brand);
  add('New #1 · Title, brand, color');
  add(item.after.product_id + ' · ' + item.after.brand);
  add('Labels describe the judged products. No purchase or catalog search was measured.');
}

function receipt(add, {result, selection}) {
  add('Saved US search · Dec 8, 2026', 'title');
  add(result.rule === 'priority' ? 'Loss · Exact becomes complement or irrelevant.' : 'Loss · Exact → irrelevant only');
  add('Gains are the reverse.');
  add(count(result.changed_first) + ' changed first results');
  breakdown(add, result);
  add('Amazon ESCI · US test split');
  add(count(result.queries) + ' searches');
  add(count(result.judged_pairs) + ' judged pairs');
  add(mean(result), 'label');
  add('The score stays fixed across both rules.');
  add('Higher scores put relevant products nearer the top.');
  add('Old · Title only');
  add('New · Title, brand and color');
  add('Only previously judged products competed.');
  add('Historical replay · Local');
  add('0 model calls · No uploads');
  add(selection.pin ? 'Pinned win · ' + selection.pin : 'No pinned win');
  add('Verifier v' + result.scorer_version + ' · ' + result.rule);
  add(result.run_id);
  add('Original rows · SHA-256', 'label');
  add(result.source_rows_sha256);
  add('Review packet · SHA-256', 'label');
  add(result.input_sha256);
  if (result.rule !== 'priority') {
    add('Local first grade · SHA-256', 'label');
    add(selection.grades.priority);
  }
  add('Local current grade · SHA-256', 'label');
  add(result.output_sha256);
}

export function SearchReview({active, width, height, canHandleInput, deferInput, onClose}) {
  const [taskVersion, setTaskVersion] = useState(2);
  const [study, setStudy] = useState({rule:'priority', id:'pair-117', panel:'queue', scroll:0});
  const [attempt, setAttempt] = useState(0);
  const [review, setReview] = useState(null);
  const [disk, setDisk] = useState(null);
  const [view, setView] = useState('review');
  const [scroll, setScroll] = useState(0);
  const pending = useRef(null);
  const displayed = useRef(null);

  function load(read) {
    const controller = new AbortController();
    pending.current = controller;
    setReview(null);
    read(controller.signal).then(
      value => {
        if (controller.signal.aborted) return;
        // A different process may have changed the selection while this view was hidden.
        if (displayed.current && displayed.current.checksum !== value.selection.checksum) show('review');
        setReview(value);
      },
      error => { if (!controller.signal.aborted) setReview(error); });
  }
  useLayoutEffect(() => {
    if (active) load(openReview);
    else setReview(null);
    return () => pending.current?.abort();
  }, [active, attempt]);
  useLayoutEffect(() => {
    if (review?.selection) displayed.current = review.selection;
  }, [review]);
  const result = review?.result;
  useLayoutEffect(() => {
    setDisk(active && result && view === 'disk' ? readDisk(result) : null);
  }, [active, view, result]);
  const focus = review?.selection?.focus;
  const pin = review?.selection?.pin;
  // The same evidence can change while someone is reading it or while Explore has focus.
  useEffect(() => {
    if (!active || !result) return;
    const timer = setInterval(() => {
      try { checkReview(review); } catch (error) { setReview(error); }
      if (disk && !readDisk(result)) setDisk(null);
    }, 500);
    return () => clearInterval(timer);
  }, [active, review, disk]);

  const short = width < 30 || height < 14;
  const rows = [];
  const add = (value, kind, indent = 0) => {
    for (const line of wrapParagraph(visibleText(value), width - indent)) rows.push({text:' '.repeat(indent) + line, kind});
  };
  const actions = [];
  if (short) {
    add('Review search changes', 'title');
    add('Enlarge pane to 34×18');
  } else if (review instanceof Error) {
    if (review instanceof ReviewUnavailable) {
      add('Saved review unavailable', 'title');
      add('Check for another open review. Restore review.json if damaged, then try again.');
    } else {
      add('Search evidence unavailable', 'title');
      add('Restore the original packet, summary and local verifier, then recheck.');
    }
    actions.push('Enter retry');
  } else if (!result) {
    add('Checking saved US results…', 'title');
  } else if (view === 'review') {
    overview(add, review, height >= 20 && width >= 78);
    actions.push('↑↓ Enter inspect · i receipt',
      (pin ? 'p Unpin' : 'p Pin win') + (result.rule === 'priority' ? ' · r Irrelevant only' : ' · r Original rule'));
  } else if (view === 'disk' && !disk) {
    add('Disk evidence unavailable', 'title');
    add('Restore the matching recorded receipt and trace, then try again.');
    actions.push('Enter retry');
  } else {
    if (view === 'disk') diskDetail(add, disk);
    else if (view === 'case') caseDetail(add, focus === lossId ? result.inspection : result.pin, pin);
    else receipt(add, review);
    if (view === 'receipt' && diskInstalled) actions.push('d Recorded Disk check');
    actions.push('↑↓ scroll · Home/End');
  }
  if (!short && view === 'review' && result) {
    actions.push(studyInstalled ? 't Agent task · s Trial' : 't Agent task · No uploads');
  }
  const space = height - actions.length;
  const last = Math.max(0, rows.length - space);
  const start = Math.min(scroll, last);

  function show(next) {
    setScroll(0);
    setView(next);
  }

  const child = active && !short && result && (view === 'task' || view === 'study');
  useInput((input, key) => {
    if (!canHandleInput() || key.eventType === 'release' || key.meta || key.ctrl || key.tab) return;
    const up = key.upArrow || input === 'k';
    const down = key.downArrow || input === 'j';
    if (key.eventType === 'repeat' && !up && !down) return;
    if (key.escape) {
      deferInput();
      if (view === 'review' || !result) onClose();
      else show(view === 'disk' ? 'receipt' : 'review');
      return;
    }
    if (short || !review) return;
    deferInput();
    if (!result) {
      if (key.return) setAttempt(attempt + 1);
      return;
    }
    try {
      checkReview(review);
      if (view === 'review') {
        if (up || down) {
          const next = up ? lossId : winId;
          if (next !== focus) setReview(saveChoice(review, {focus:next}));
        }
        if (input === 'p') setReview(saveChoice(review, {pin:pin ? null : winId}));
        if (input === 'r') load(signal => changeRule(review, signal));
      }
    } catch (error) {
      setReview(error);
      return;
    }
    if (view === 'review') {
      if (key.return) show('case');
      if (input === 'i') show('receipt');
      if (input === 't') show('task');
      if (input === 's' && studyInstalled) show('study');
    } else {
      if (view === 'receipt' && diskInstalled && input === 'd') return show('disk');
      if (view === 'disk') {
        if (!disk && key.return) {
          setScroll(0);
          setDisk(readDisk(result));
        }
        if (!disk) return;
        if (!readDisk(result)) return setDisk(null);
      }
      if (key.home || key.end) setScroll(key.home ? 0 : last);
      if (up || down) setScroll(Math.min(last, Math.max(0, start + (up ? -1 : 1))));
    }
  }, {isActive:active && !child});
  if (!active) return null;
  if (child) {
    const common = {width, height, canHandleInput, deferInput, onClose:() => show('review')};
    return view === 'task' ? h(AgentTask, {...common, review, version:taskVersion, setVersion:setTaskVersion})
      : h(SavedStudy, {...common, study, setStudy});
  }
  return h(Box, {width, height, flexDirection:'column', overflow:'hidden'},
    rows.slice(start, start + space).map(({text, kind}, key) =>
      h(Text, {key, ...styles[kind], wrap:'truncate-end'}, text || ' ')),
    h(Box, {marginTop:'auto', flexDirection:'column'}, actions.map((text, key) =>
      h(Text, {key, color:accent, wrap:'truncate-end'}, text))));
}
