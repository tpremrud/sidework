import {existsSync} from 'node:fs';
import {join} from 'node:path';
import React, {useEffect, useLayoutEffect, useState} from 'react';
import {Box, Text, useInput} from 'ink';
import {root} from './job-client.mjs';
import {readSmall, score, sha} from './search-review-data.mjs';
import {rowText, wrapParagraph} from './text.mjs';

const h = React.createElement;
const accent = '#89c7b6';
const packet = join(root, 'experiments/search/review/fixtures/study-us-v2.json');
const digest = '8c5b2bb4a42d6e32c9ba1fad019ba143ca834e582352f39450596a8da7c43b36';
const queueHash = 'd7b58cdf65bd197beba536a39d2324466f186edb4bfa7c670b3a67718c371dd4';
const labels = {E:'Exact', S:'Substitute', C:'Complement', I:'Irrelevant'};
const rules = {
  priority:'86ffc39d7ffd3e6b7575c15364531f29f27defbba789effe63a12f272bdd7cff',
  irrelevant:'bfedff2f3cfe5f041a46384fe658f42ea902164424616b8b435668fcccbb5699',
};
export const studyInstalled = existsSync(packet);

function intact() {
  try { return sha(readSmall(packet)) === digest; } catch { return false; }
}

async function diagnostic(rule, signal) {
  if (!intact()) return false;
  const result = await score('study-verify',
    ['--rule', rule, '--case', 'pair-117', '--pin', 'pair-148'], signal, packet, digest);
  // A verified diagnostic of a failed run must never become a valid trial grade.
  if (!intact() || result.input_sha256 !== digest || result.output_sha256 !== rules[rule]
    || result.status !== 'withheld' || result.diagnostic_status !== 'verified' || result.recommend_second_trial
    || result.queue_sha256 !== queueHash || sha(JSON.stringify(result.queue.map(row => row.id)) + '\n') !== queueHash) {
    return false;
  }
  return result;
}

function overview(add, result, index, width, tall) {
  const {coverage, queue, manual_first, risk_ties_at_cutoff:ties} = result;
  const current = queue[index];
  const tiedLosses = queue.filter(row => row.risk_floor === 0 && row.in_filter && row.transition[0] === 'E').length;
  add('Saved trial · Verdict withheld', 'title');
  add(coverage.responses_expected + ' delivered · ' + coverage.valid_completions + ' valid');
  add('Incomplete · ' + coverage.pairs_complete + ' of ' + coverage.pairs_expected + ' pairs', 'label');
  add('One reply totaled 102%.');
  add('US diagnostic · Same 20 slots', 'title');
  add(manual_first.inspections + ' manual · ' + queue.filter(row => row.risk_floor > 0).length + ' >0 · ' + ties.selected_tied + ' tied at 0');
  add(result.rule === 'priority' ? 'Exact ↔ complement/irrelevant' : 'Exact ↔ irrelevant only');
  add(result.urgent_losses + ' losses · ' + result.reverse_gains + ' gain flagged', 'label');
  add(tiedLosses + ' loss came from a tiebreak.');
  if (tall) {
    add('');
    add('Saved US development sample · Two product orders per case.');
    add('The manual check used one of the 20 slots. The other 19 used the saved risk order.');
    add('A hash broke the tie at zero. This count includes that selection.');
    add('');
  }
  add('› ' + (index + 1) + '/20 · ' + current.id + ' · ' + (index === 0 ? 'Manual' : current.risk_floor ? 'Ranked' : 'Tied'), 'selected');
  add(rowText(current.query || 'Labels only', width));
}

function details(add, result, index) {
  const row = result.queue[index];
  const context = [result.inspection, result.pin].find(item => item.id === row.id);
  const method = index === 0 ? 'Manual' : row.risk_floor === 0 ? 'Hash tie' : 'Ranked';
  add(method + ' · ' + (index + 1) + '/20 · ' + row.id, 'title');
  if (index === 0) add('One reply totaled 102%.');
  add(context?.query ?? 'Labels only', 'title');
  add('Old #1 · ' + labels[row.transition[0]], 'label');
  if (context) add(context.before.title);
  add('New #1 · ' + labels[row.transition[1]], 'label');
  if (context) add(context.after.title);
  add(row.in_filter ? (row.transition[0] === 'E' ? 'Loss under this rule' : 'Gain flagged under this rule') : 'Outside this rule');
  if (!context) add('This packet omits the query and product titles for this slot.');
  if (index === 0) add('Set aside for manual inspection before counting losses. No model grade for this pair.');
  else if (row.risk_floor === 0) add('The risk score was zero. A fixed hash put this case in the queue.');
  add('Saved diagnostic only. The trial verdict remains withheld.');
}

function receipt(add, result) {
  const {risk_ties_at_cutoff:ties, coverage, provenance} = result;
  add('US trial · Verdict withheld', 'title');
  add('Incomplete · ' + coverage.pairs_complete + ' of ' + coverage.pairs_expected + ' pairs');
  add(result.failure_id + ' totaled 102%.');
  add('Slot 1 went to manual review.');
  add(ties.selected_tied + ' of 19 ranked slots came from ' + ties.total_tied + ' cases tied at zero.');
  add('A fixed hash put the puzzle loss in slot 18.');
  add('This is a diagnostic count. The model alone cannot take credit for all the losses.');
  add('Only two slots include product details.');
  add('Training sample · Amazon ESCI');
  add('Two product orders per case. The lower of the two risk scores set the order.');
  add('Original · Exact to complement or irrelevant.');
  add('Narrow · Exact to irrelevant.');
  add('Flagged gains count the reverse change. The 20 slots stay fixed.');
  add('No new model calls or uploads.');
  add(result.run_id, 'label');
  for (const [title, hash] of [['Saved responses', provenance.responses_sha256],
    ['Strict grade', provenance.strict_score_sha256], ['Queue', result.queue_sha256],
    ['Review packet', result.input_sha256], ['Diagnostic', result.output_sha256]]) {
    add(title + ' · SHA-256', 'label');
    add(hash);
  }
}

export function SavedStudy({width, height, study, setStudy, canHandleInput, deferInput, onClose}) {
  const {rule, id, panel, scroll} = study;
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const update = changes => setStudy({...study, ...changes});
  useLayoutEffect(() => {
    const controller = new AbortController();
    setResult(null);
    diagnostic(rule, controller.signal).catch(() => false).then(value => {
      if (!controller.signal.aborted) setResult(value);
    });
    return () => controller.abort();
  }, [rule, attempt]);
  useEffect(() => {
    if (!result) return;
    const timer = setInterval(() => { if (!intact()) setResult(false); }, 500);
    return () => clearInterval(timer);
  }, [result]);

  const rows = [], actions = [];
  function add(text, kind) {
    for (const line of wrapParagraph(text, width)) rows.push({line, kind});
  }
  const index = result ? result.case_ids.indexOf(id) : -1;
  if (result === false) {
    add('Trial evidence unavailable', 'title');
    add('Restore the original study file and local verifier, then retry.');
    actions.push('Enter retry');
  } else if (!result) {
    add('Checking saved trial…');
  } else if (panel === 'queue') {
    overview(add, result, index, width, height >= 21 && width >= 82);
    actions.push('↑↓ slot · Enter inspect', 'e next example · i receipt',
      rule === 'priority' ? 'r Irrelevant only' : 'r Original rule');
  } else {
    if (panel === 'receipt') receipt(add, result);
    else details(add, result, index);
    actions.push('↑↓ scroll · Home/End');
  }
  const space = height - actions.length;
  const last = Math.max(0, rows.length - space);
  const start = result ? Math.min(scroll, last) : 0;

  useInput((input, key) => {
    if (!canHandleInput() || key.eventType === 'release' || key.meta || key.ctrl || key.tab) return;
    const step = key.upArrow || input === 'k' ? -1 : key.downArrow || input === 'j' ? 1 : 0;
    if (key.eventType === 'repeat' && !step) return;
    deferInput();
    if (key.escape) {
      if (panel !== 'queue' && result) update({panel:'queue', scroll:0});
      else onClose();
      return;
    }
    if (!result) {
      if (key.return && result === false) setAttempt(attempt + 1);
      return;
    }
    if (!intact()) return setResult(false);
    if (panel !== 'queue') {
      if (key.home || key.end) update({scroll:key.home ? 0 : last});
      if (step) update({scroll:Math.max(0, Math.min(last, start + step))});
      return;
    }
    if (input === 'r') update({rule:rule === 'priority' ? 'irrelevant' : 'priority'});
    if (input === 'i' || key.return) update({panel:key.return ? 'case' : 'receipt', scroll:0});
    if (input === 'e') {
      const examples = result.inspectable_ids;
      update({id:examples.find(item => result.case_ids.indexOf(item) > index) ?? examples[0]});
    }
    const end = result.queue.length - 1;
    if (key.home || key.end) update({id:result.case_ids[key.home ? 0 : end]});
    if (step) update({id:result.case_ids[Math.max(0, Math.min(end, index + step))]});
  });

  return h(Box, {width, height, flexDirection:'column', overflow:'hidden'},
    rows.slice(start, start + space).map(({line, kind}, key) =>
      h(Text, {key, bold:kind === 'title', color:kind === 'label' ? accent : kind === 'selected' ? 'black' : undefined,
        backgroundColor:kind === 'selected' ? accent : undefined, wrap:'truncate-end'}, line || ' ')),
    h(Box, {marginTop:'auto', flexDirection:'column'}, actions.map((text, key) =>
      h(Text, {key, color:accent, wrap:'truncate-end'}, text))));
}
