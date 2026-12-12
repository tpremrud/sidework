import React, {useLayoutEffect, useState} from 'react';
import {Box, Text, useInput} from 'ink';
import {visibleText} from './job-client.mjs';
import {wrapParagraph} from './text.mjs';
import {installed, lossId, verifySearch, winId} from './search-review-data.mjs';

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

function overview(add, result, focus, wide) {
  add('Ship the new search ranking?', 'title');
  add('Historical US · Amazon ESCI', 'muted');
  add(mean(result));
  add(count(result.changed_first) + ' of ' + count(result.queries) + ' #1s changed');
  add(result.urgent_losses + ' losses · ' + result.reverse_gains + ' gains', 'label');
  add('Exact ↔ complement/irrelevant', 'muted');
  if (wide) add('');
  function row(id, text, change) {
    const selected = focus === id;
    add((selected ? '› ' : '') + text, selected ? 'selected' : 'title', selected ? 0 : 2);
    add(change, undefined, 2);
  }
  row(lossId, 'Loss · pink lights', 'LED strips → curtains');
  row(winId, 'Win · sewing machine', 'Book → Viking Jade 20');
  if (wide) {
    add('');
    add('Keeping the new order loses the lights. Rolling it back loses the machine.');
    add('Check both cases before deciding. These two examples cannot settle a release.', 'muted');
  }
}

function caseDetail(add, item) {
  add(item.query, 'title');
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

function receipt(add, result) {
  add('Saved US search · Dec 8, 2026', 'title');
  add('Amazon ESCI · US test split');
  add(count(result.queries) + ' searches');
  add(count(result.judged_pairs) + ' judged pairs');
  add(count(result.changed_first) + ' changed first results');
  add(mean(result), 'label');
  add('Higher scores put relevant products nearer the top.');
  add('Old · Title only');
  add('New · Title, brand and color');
  add('Only previously judged products competed.');
  add('Historical replay · Local');
  add('0 model calls · No uploads');
  add('Exact to complement or irrelevant counts as a loss. Gains are the reverse.');
  add('Verifier v' + result.scorer_version + ' · ' + result.rule);
  add(result.run_id);
  add('Original rows · SHA-256', 'label');
  add(result.source_rows_sha256);
  add('Review packet · SHA-256', 'label');
  add(result.input_sha256);
  add('Result · SHA-256', 'label');
  add(result.output_sha256);
}

export function SearchReview({active, width, height, canHandleInput, deferInput, onClose}) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState(null);
  const [focus, setFocus] = useState(lossId);
  const [view, setView] = useState('review');
  const [scroll, setScroll] = useState(0);
  useLayoutEffect(() => {
    setResult(null);
    if (!active) return;
    const controller = new AbortController();
    verifySearch('priority', controller.signal).then(
      value => { if (!controller.signal.aborted) setResult(value); },
      () => { if (!controller.signal.aborted) setResult(false); });
    return () => controller.abort();
  }, [active, attempt]);

  const short = width < 30 || height < 14;
  const rows = [];
  const add = (value, kind, indent = 0) => {
    for (const line of wrapParagraph(visibleText(value), width - indent)) rows.push({text:' '.repeat(indent) + line, kind});
  };
  const actions = [];
  if (short) {
    add('Review search changes', 'title');
    add('Enlarge pane to 34×18');
  } else if (result === false) {
    add('Search evidence unavailable', 'title');
    add('Restore the original packet, summary and local verifier, then recheck.');
    actions.push('Enter retry');
  } else if (!result) {
    add('Checking saved US results…', 'title');
  } else if (view === 'review') {
    overview(add, result, focus, height >= 20 && width >= 78);
    actions.push('↑↓ case · Enter inspect', 'i receipt');
  } else {
    if (view === 'case') caseDetail(add, focus === lossId ? result.inspection : result.pin);
    else receipt(add, result);
    actions.push('↑↓ scroll · Home/End');
  }
  if (!short && view === 'review') actions.push('Offline · $0 · 0 model calls');
  const space = height - actions.length;
  const last = Math.max(0, rows.length - space);
  const start = Math.min(scroll, last);

  function show(next) {
    setScroll(0);
    setView(next);
  }

  useInput((input, key) => {
    if (!canHandleInput() || key.eventType === 'release' || key.meta || key.ctrl || key.tab) return;
    const up = key.upArrow || input === 'k';
    const down = key.downArrow || input === 'j';
    if (key.eventType === 'repeat' && !up && !down) return;
    if (key.escape) {
      deferInput();
      if (view === 'review' || !result) onClose();
      else show('review');
      return;
    }
    if (short || result === null) return;
    deferInput();
    if (!result) {
      if (key.return) setAttempt(attempt + 1);
    } else if (view === 'review') {
      if (up || down) setFocus(up ? lossId : winId);
      if (key.return) show('case');
      if (input === 'i') show('receipt');
    } else {
      if (key.home || key.end) setScroll(key.home ? 0 : last);
      if (up || down) setScroll(Math.min(last, Math.max(0, start + (up ? -1 : 1))));
    }
  }, {isActive:active});
  if (!active) return null;
  return h(Box, {width, height, flexDirection:'column', overflow:'hidden'},
    rows.slice(start, start + space).map(({text, kind}, key) =>
      h(Text, {key, ...styles[kind], wrap:'truncate-end'}, text || ' ')),
    h(Box, {marginTop:'auto', flexDirection:'column'}, actions.map((text, key) =>
      h(Text, {key, color:accent, wrap:'truncate-end'}, text))));
}
