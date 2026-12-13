import stringWidth from 'string-width';
import {visibleText} from './job-client.mjs';

const characters = new Intl.Segmenter(undefined, {granularity: 'grapheme'});
const clock = new Intl.DateTimeFormat('en-US', {
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', timeZoneName: 'short',
});
const day = new Intl.DateTimeFormat('en-US', {year: 'numeric', month: 'short', day: 'numeric'});
const numeric = new Intl.NumberFormat('en-US');
const shown = value => Number.isSafeInteger(value) ? numeric.format(value) : '—';
const short = id => id.slice(0, 6);
const label = state => state[0].toUpperCase() + state.slice(1);
const origins = new Map([
  ['local', 'Local'], ['archil-exec', 'Live · Archil'], ['openai-responses', 'Live · OpenAI'],
  ['intercepted', 'Simulated'],
]);
const origin = run => run.grade ? 'Local regrade' : origins.get(run.backend) ?? 'Unverified';

export function hostedOffer(plan) {
  const offer = plan?.availability;
  return plan?.inference?.enabled === true && offer?.ready === true
    && ['live', 'intercepted'].includes(offer.mode) && /^[a-f0-9]{32}$/.test(offer.approval)
    && Number.isFinite(offer.expires) && Date.now() < offer.expires * 1000;
}

export function fit(text, width) {
  const safe = String(text).replace(/[\p{Cc}\p{Cf}]/gu, ' ');
  if (stringWidth(safe) <= width) return safe;
  let row = '';
  for (const {segment} of characters.segment(safe)) {
    if (stringWidth(row + segment) >= width) break;
    row += segment;
  }
  return row + '…';
}

function wrap(text, width) {
  const lines = [];
  let row = '';
  for (const {segment} of characters.segment(visibleText(text))) {
    if (stringWidth(row + segment) > width) {
      const end = row.lastIndexOf(' ');
      lines.push(end > width / 2 ? row.slice(0, end) : row);
      row = end > width / 2 ? row.slice(end + 1) : '';
    }
    row = (row + segment).trimStart();
  }
  return [...lines, row];
}

// Break from the right so the filename extension and cursor stay together.
function pathRows(text, width, cursor = true) {
  const rows = [];
  let line = cursor ? '▏' : '';
  for (const {segment} of [...characters.segment(text)].reverse()) {
    if (stringWidth(segment + line) > width) {
      rows.unshift(line);
      line = '';
    }
    line = segment + line;
  }
  // Avoid a lone slash above the first full line. Keep the suffix on the last row.
  if (rows.length && stringWidth(line) < 4) {
    for (const {segment} of characters.segment(rows[0])) {
      line += segment;
      rows[0] = rows[0].slice(segment.length);
      if (stringWidth(line) >= Math.floor(width / 2)) break;
    }
  }
  return [line, ...rows];
}

function date(value) {
  const time = new Date(value);
  return value && Number.isFinite(time.getTime()) ? day.format(time) : '—';
}

function time(value) {
  const at = new Date(value);
  return value && Number.isFinite(at.getTime()) ? clock.format(at) : '—';
}

function elapsed(seconds = 0) {
  return seconds < 1 ? Math.round(seconds * 1000) + 'ms' : seconds.toFixed(1) + 's';
}

function coverage(run) {
  if (run.status === 'damaged') return 'Evidence missing or changed';
  if (run.status === 'publishing') return 'Receipt pending';
  const result = run.graded + ' of ' + run.total + ' graded';
  if (run.graded === run.total && !run.finished_at) return 'Saving checked result…';
  if (run.graded === run.total) return result + ' · ' + run.passed + ' matched';
  return (run.finished_at ? 'Incomplete · ' : '') + result;
}

export function experimentResult(run) {
  return {
    id: run.id, outcome: coverage(run), time: run.finished_at || run.submitted_at,
    evidence: run.id, provenance: origin(run), action: {key: 'Enter', label: 'View result'},
  };
}

function fileDetails(add, manifest) {
  if (manifest.inference) {
    const {inference, spec} = manifest;
    add('Proposed requests', 'title');
    add(inference.endpoint, 'accent');
    add(spec.model.id + ' · High · Standard');
    add('Closed JSON · no tools · store false');
    add('Key reference · OPENAI_API_KEY', 'quiet');
    add('Limit $' + inference.max_openai_usd + ' · 0 retries');
    add(inference.cancellation_policy);
    add('Price source', 'quiet');
    add(inference.prices);
    for (const packet of manifest.packets || []) {
      add(packet.id + ' · ' + packet.method + ' body SHA-256', 'title');
      add(packet.body_sha256);
      for (const line of packet.json.input.split('\n')) add(line);
    }
    if (manifest.packets?.length) {
      add('Required answer format', 'title');
      add(JSON.stringify(manifest.packets[0].json.text.format.schema));
    }
  }
  if (manifest.spec.compute.backend === 'archil-exec') {
    add('Archil Disk · ' + manifest.spec.dataset.disk, 'accent');
    if (manifest.availability?.reason) add(manifest.availability.reason, 'warning');
    add('Up to ' + manifest.limits.max_exec + ' worker and verification calls including setup');
    add('4 CPUs · 8 GiB each · network off in each worker');
    add('Max 5.05 GB stored · 100 MB out · 100 KiB receipt');
    add('Model · ' + manifest.spec.model.id);
    add('Note · ' + manifest.spec.variants[1].note);
    add('Prompt', 'title');
    add(manifest.spec.prompt);
  }
  add('Reads', 'accent');
  for (const file of manifest.reads) add(file);
  add('Writes · new run folder', 'accent');
  add(manifest.results);
  add('Question', 'accent');
  add(manifest.display.question);
  add(manifest.display.scope);
  add('Task · ' + manifest.spec.task);
  add('Runner · ' + manifest.spec.runner);
  add('Grader · ' + manifest.spec.grader);
  for (const [key, hash] of Object.entries({...manifest.hashes, plan: manifest.digest})) {
    add(key + ' · SHA-256', 'quiet');
    add(hash);
  }
}

function previewLines(add, plan) {
  const {spec, provenance, case_ids: ids} = plan;
  const {max_parallel: maximum, retries_per_job: retries, timeout_seconds: timeout} = spec.compute;
  add(spec.name, 'title', true);
  if (plan.inference) {
    const ready = hostedOffer(plan);
    const fake = ready && plan.availability.mode === 'intercepted';
    add(!ready ? 'OpenAI · Preview only' : fake ? 'Simulated · No API' : 'Live · Approval required', 'warning');
    add('Responses API · Luna High');
    add('0 model calls · No uploads', 'accent');
    add(plan.jobs + (fake ? ' simulated replies' : ' proposed requests'));
    if (fake) add('Local interception · $0.00');
    else {
      add('OpenAI limit $' + plan.inference.max_openai_usd);
      add('Est. $' + (plan.inference.estimated_cents / 100).toFixed(2) + ' · 0 retries');
    }
    add(shown(plan.limits.max_output_tokens) + ' tokens incl. reasoning');
    add(ids.join(' · '), 'accent');
    if (ready) {
      add('Expires ' + time(plan.availability.expires * 1000));
      add('Esc disarms this offer.');
    } else add('Needs a separate controller.', 'warning');
    return;
  }
  if (spec.compute.backend === 'archil-exec') {
    add('Live · Archil · ' + spec.dataset.disk, 'warning');
    add(plan.jobs + ' jobs · ' + ids.length + (ids.length === 1 ? ' case' : ' cases'));
    add('Max $' + plan.cost_usd + ' incl. setup + checks', 'title');
    add(plan.model_calls + ' model calls on Archil');
    add('Qwen 2.5 · 7B · GGUF');
    add('Up to ' + maximum + ' at once · ' + timeout + 's each');
    add(ids.join(' · '), 'accent');
    add(retries + ' retries · ' + plan.limits.max_exec + ' exec cap');
    add(spec.variants.map(x => x.id).join(' vs '), 'title');
    add('Checks numbers and citations');
    add('Uploads public rows, task, optional note, model and reviewed code.');
    add('Save  ' + spec.results.path + '/<run>');
    return;
  }
  add('Local · ' + provenance, 'accent');
  add(plan.jobs + ' jobs · ' + ids.length + (ids.length === 1 ? ' case' : ' cases') + ' · $' + plan.cost_usd);
  add('0 model calls · No uploads');
  add('Up to ' + Math.min(maximum, plan.jobs) + ' at once · ' + timeout + 's limit');
  add(retries + ' retries per job');
  add(spec.variants.map(x => x.id).join(' vs '), 'title');
  add('Read  ' + spec.dataset.path);
  add('Save  ' + spec.results.path + '/<run>');
  add('Check · ' + spec.grader, 'quiet');
  add('Run · ' + spec.runner, 'quiet');
  add('Task · ' + spec.task, 'quiet');
}

function compactId(value, width, tag = '') {
  if (stringWidth(value) <= width) return value;
  const start = tag && width >= 9 ? tag + '·' : '';
  const suffix = value.match(/[-_.][a-zA-Z0-9]{1,3}$/)?.[0] ??
    [...characters.segment(value)].slice(-4).map(s => s.segment).join('');
  const remaining = width - stringWidth(start + suffix);
  if (remaining < 2) return fit(start + value, width);
  return start + fit(value, remaining).replace(/[-_.]…$/, '…') + suffix;
}

function cell(value, width) {
  return value + ' '.repeat(Math.max(0, width - stringWidth(value)));
}

const armId = (value, index, width) => compactId(value, width, index ? 'B' : 'A');

function comparisonTable(add, display, pair, reference) {
  const headers = ['Field', 'Reference', ...pair.map((j, i) => armId(j.variant, i, 16))];
  const rows = Object.entries(display.labels).map(([key, title]) =>
    [title, shown(reference[key]), ...pair.map(job => shown(job.answer?.[key]))]);
  const lens = headers.map((_, i) => Math.max(...[headers, ...rows].map(row => stringWidth(row[i]))));
  const align = cells => cells.map((cell, i) => i === 0 ? cell.padEnd(lens[i]) : cell.padStart(lens[i])).join('    ');
  add(align(headers), 'quiet', true);
  for (const row of rows) add(align(row), 'normal', true);
}

function amountRows(add, fields, values, width, role) {
  let row = '';
  for (const [key, title] of fields) {
    const field = title + ' ' + shown(values[key]);
    const joined = row ? row + '   ' + field : field;
    if (row && stringWidth(joined) > width) {
      add(row, role);
      row = field;
    } else row = joined;
  }
  if (row) add(row, role);
}

function jobState(job) {
  if (job.state !== 'failed') return job.state;
  if (job.error === 'Not sent' || job.record?.status === 'unsent') return 'not sent';
  if (job.error === 'Call unconfirmed. No retry.' || job.record?.status === 'uncertain') return 'unconfirmed';
  return 'failed';
}

function jobLabel(job) {
  const state = jobState(job);
  return label(state === 'failed' && job.record && job.record.status !== 'answered' ? job.record.status : state);
}

function provenance(run) {
  const source = run.manifest.provenance;
  if (!run.grade && run.backend === 'openai-responses' && source.startsWith('OpenAI · ')) return 'Live · ' + source;
  return origin(run) + ' · ' + source;
}

const spellingOnly = (run, job) => run.daily?.spelling_only.includes(job.slot);
const spellingReason = 'Strict · Today vs today';

function strictColumnNote(run, job) {
  if (spellingOnly(run, job)) return spellingReason;
  // Presentation only. A second error can keep the answer wrong after fixing the label.
  if (!run.grade && run.daily && job.citations?.some(cell => cell.includes(' · Today · '))) {
    return 'Strict requires today';
  }
}

function compare(add, run, index, width) {
  const {display} = run.manifest;
  const pair = run.jobs.slice(index * 2, index * 2 + 2);
  const item = run.cases[index];
  const reference = pair.find(job => job.reference)?.reference;
  add(item.case_id + ' · ' + item.units, 'title');
  if (run.grade) add(run.grade.scope, 'accent');
  if (reference) add('Reference · ' + display.labels[display.summary] + ' ' + shown(reference[display.summary]), 'accent');
  if (reference && width < 82) {
    const other = Object.entries(display.labels).filter(([key]) => key !== display.summary);
    amountRows(add, other, reference, width, 'accent');
  }
  if (reference && width >= 82) {
    add('');
    comparisonTable(add, display, pair, reference);
    add('');
  }
  for (const job of pair) {
    const grade = job.passed === true ? 'Match' : job.passed === false ? 'Miss' : jobLabel(job);
    const changed = typeof job.original_passed === 'boolean' && job.original_passed !== job.passed;
    const previous = job.original_passed ? 'Was a match' : 'Was a miss';
    const title = job.variant + ' · ' + grade;
    const combined = title + ' · ' + previous;
    if (changed && stringWidth(combined) <= width) add(combined, 'title');
    else {
      add(title, 'title');
      if (changed) add(previous, 'accent');
    }
    if (job.error && job.error !== grade) add(job.error, 'warning');
    const columnNote = strictColumnNote(run, job);
    if (columnNote) {
      add('Numbers ' + (job.numbers_ok ? '✓' : '✗') + ' · ' + job.correct_cells + '/6 accepted');
      add(columnNote, 'warning');
    } else if (run.grade?.rule === 'refund-daily-case-v2' && typeof job.numbers_ok === 'boolean') {
      add('Numbers ' + (job.numbers_ok ? '✓' : '✗') + ' · ' + job.correct_cells + '/6 cells');
      if (job.citation_issues.length) add(job.citation_issues.join(', '), 'warning');
    } else if (!run.grade && typeof job.numbers_ok === 'boolean') {
      add('Numbers ' + (job.numbers_ok ? '✓' : '✗') + ' · Evidence ' + (job.evidence_ok ? '✓' : '✗'));
      if (width >= 82) add(job.correct_cells + ' correct cells' + (job.citation_issues?.length ? ' · ' + job.citation_issues.join(', ') : ''), 'quiet');
    }
    if (!job.answer || (reference && width >= 82)) continue;
    amountRows(add, Object.entries(display.labels), job.answer, width);
  }
  const source = provenance(run);
  if (stringWidth(source) <= width) add(source, 'quiet');
  else {
    add(origin(run), 'quiet');
    add(run.manifest.provenance, 'quiet');
  }
  if (!run.grade) {
    add('Grading rule', 'title');
    add(display.scope, 'quiet');
  }
}

const markers = {
  queued: '😞', starting: '…', running: '🏃', saved: '🫡', recovering: '🔄', verifying: '◇',
  failed: '❌', unconfirmed: '!', 'not sent': '–', unknown: '?', complete: '✓', canceled: '×', interrupted: 'Ⅱ',
};

function band(add, run, names, width) {
  const cells = names.map((name, i) => {
    const row = run.jobs.filter((_, slot) => slot % 2 === i);
    return armId(name, i, 14) + '  ' + row.map(job => markers[jobState(job)] || '?').join('');
  });
  add(cells.join('     '), 'accent', true);
  add('😞 Queued   🏃 Running   🫡 Saved   🔄 Recovering   ❌ Failed   ✓ Done', 'quiet', true);
  const extra = ['starting', 'verifying', 'unknown', 'interrupted', 'canceled', 'unconfirmed', 'not sent']
    .filter(state => run.jobs.some(job => jobState(job) === state))
    .map(state => markers[state] + ' ' + label(state));
  if (extra.length) add(extra.join('   '), 'quiet', true);
}

function savedPause(run) {
  return run.status === 'interrupted' && run.events?.at(-1)?.state === 'paused_after_save';
}

export function canResume(run) {
  if (run.manifest?.hosted) return !run.finished_at && ['interrupted', 'publishing'].includes(run.status);
  return !run.finished_at && !(run.backend === 'archil-exec' && run.status === 'running');
}

export function reviewLiveResume(run, resized = false) {
  return run?.backend === 'archil-exec' && !run.finished_at && !run.cancel_requested && (resized || !savedPause(run))
    && ['queued', 'interrupted'].includes(run.status);
}

const interruptionLabels = new Set([
  'Call unconfirmed. No retry.', 'Check storage and access', 'Reservation expired',
  'Restore the original queue', 'Controller changed', 'Check reservation and files',
]);

function interruption(add, run) {
  if (!['failed', 'interrupted'].includes(run.status) || savedPause(run)) return;
  // A reason belongs to the run even when neither worker got as far as starting.
  const events = run.events || [];
  const latest = events.findLast(e => e.slot == null && ['started', 'interrupted', 'failed'].includes(e.state));
  let reason = 'Controller stopped';
  if (run.manifest?.hosted && run.unresolved_attempts) reason = 'Call unconfirmed. No retry.';
  else if (run.status === 'failed') reason = 'Receipt save failed';
  else if (latest?.state === 'interrupted') {
    reason = interruptionLabels.has(latest.detail) ? latest.detail : 'Check reservation and files';
  } else if (run.jobs.some(j => j.state === 'unknown' &&
    events.findLast(e => e.slot === j.slot && e.attempt === j.attempt)?.state === 'unknown')) {
    reason = 'Call unconfirmed. No retry.';
  }
  const saved = run.jobs.filter(j => j.output_hash).length;
  let step = run.started_at ? 'Controller started' : 'Queue saved';
  if (events.some(e => e.state === 'running')) step = run.manifest?.hosted ? 'Request reserved' : 'Worker started';
  if (run.manifest?.hosted && events.some(e => e.state === 'received')) step = 'Response recorded';
  if (saved) step = saved + (saved === 1 ? ' answer saved' : ' answers saved');
  if (run.archil_sha) step = 'Archil receipt checked';
  add(reason, 'warning');
  add('Last · ' + step, 'quiet');
}

function grid(add, run, index, width, available) {
  const {display, spec} = run.manifest;
  const reference = run.jobs.find(j => j.case_index === index && j.reference)?.reference;
  add(run.grade ? 'Regrade · ' + run.grade.rule : run.name, 'title', true);
  if (reference) {
    const total = 'Reference · ' + display.labels[display.summary] + ' ' + shown(reference[display.summary]);
    const withUnits = total + ' ' + run.cases[index].units;
    add(stringWidth(withUnits) <= width ? withUnits : total, 'accent');
  }
  add(coverage(run), run.finished_at && run.graded !== run.total ? 'warning' : 'title');
  const status = [origin(run), short(run.id), label(run.status)];
  add(status.join(stringWidth(status.join(' · ')) <= width ? ' · ' : ' '));
  interruption(add, run);
  if (run.grade) {
    add('Original · ' + run.grade.original_passed + ' matched', 'quiet');
    add('0 new model calls · $0', 'accent');
  } else add(date(run.submitted_at) + ' · ' + elapsed(run.elapsed_seconds), 'quiet');
  if (!run.grade && run.started_at) add('Started   ' + time(run.started_at), 'quiet');
  if (!run.grade && run.finished_at) add('Finished  ' + time(run.finished_at), 'quiet');
  const counts = {};
  for (const {state} of run.jobs) counts[state] = (counts[state] || 0) + 1;
  if (!run.finished_at) {
    add(Object.entries(counts).map(([state, n]) => n + ' ' + state).join(' · '));
    if (run.cancel_requested) add('Stopping queued work', 'warning');
  }
  const names = spec.variants.map(v => v.id);
  const wide = width >= 80 && available >= 20;
  if (wide) band(add, run, names, width);
  if (wide && run.backend === 'archil-exec' && run.model_calls) {
    add(run.model_calls + ' model calls confirmed · Peak overlap ' + run.peak
      + (run.archil_sha ? ' · Verified on Archil' : ''), 'accent', true);
  }
  const narrow = width < 47;
  const maxId = Math.max(...run.cases.map(c => stringWidth(c.case_id)));
  const idWidth = Math.max(15, Math.min(width - 2 * Math.max(23, names[0].length + 1, names[1].length + 1), maxId + 3));
  const col = Math.floor((width - idWidth) / 2);
  const position = (index + 1) + '/' + run.cases.length;
  if (!narrow) {
    const heading = cell(run.cases.length > 1 ? '  Case ' + position : '  Case', idWidth);
    add(heading + cell(armId(names[0], 0, col - 1), col) + armId(names[1], 1, col), 'quiet', true);
  }
  const perPair = narrow ? 3 : 1;
  const n = Math.max(1, Math.floor((available - (wide ? 15 : 10)) / perPair));
  const start = Math.max(0, Math.min(index - Math.floor(n / 2), run.cases.length - n));
  for (let i = start; i < Math.min(run.cases.length, start + n); i++) {
    const pair = run.jobs.slice(2 * i, 2 * i + 2);
    const marker = i === index ? '› ' : '  ';
    const id = run.cases[i].case_id;
    const state = job => job.state === 'complete' ? (job.passed ? 'Done · Match' : 'Done · Miss')
      : jobLabel(job);
    if (narrow) {
      const rank = (i + 1) + '/' + run.cases.length;
      const labelWidth = width - rank.length - 1;
      const title = marker + compactId(id, labelWidth - 2);
      add(cell(title, labelWidth) + ' ' + rank, i === index ? 'selected' : 'title', true);
      for (const [arm, job] of pair.entries()) {
        add(cell(armId(job.variant, arm, width - 13), width - 12) + state(job), 'normal', true);
      }
    } else {
      const title = marker + compactId(id, idWidth - 3, String(i + 1));
      add(cell(title, idWidth) + cell(state(pair[0]), col) + state(pair[1]), i === index ? 'selected' : 'normal', true);
    }
  }
  if (run.jobs.slice(index * 2, index * 2 + 2).some(job => spellingOnly(run, job))) add(spellingReason, 'warning');
  if (savedPause(run)) {
    add(width < 29 ? 'Paused before grading' : 'Saved · Paused before grading', 'warning');
    add('Paid check · $' + run.manifest.cost_usd + ' run limit', 'warning');
  }
  else if (run.status !== 'interrupted' && run.cases.length === 1) add(run.manifest.provenance, 'quiet');
  if (reference && width >= 82 && available >= 20 && run.cases.length <= 3) {
    add('');
    comparisonTable(add, display, run.jobs.slice(2 * index, 2 * index + 2), reference);
    add('');
    add(run.grade?.scope || display.scope, 'quiet');
  }
  if (run.finished_at && run.manifest.hosted && run.unresolved_attempts) {
    add('Call unconfirmed. No retry.', 'warning');
  } else if (run.finished_at && run.manifest.hosted && run.jobs.every(j => jobState(j) === 'not sent')) {
    add('No requests sent.', 'warning');
  } else if (run.jobs.some(j => j.error && j.state === 'failed')) add('Inspect the failed job', 'warning', true);
}

function runDetails(add, run) {
  add(run.name, 'title', true);
  add(provenance(run), 'accent');
  interruption(add, run);
  if (run.grade) {
    add('Linked grade · ' + run.grade.rule, 'title');
    add(run.grade.scope);
    add('Saved ' + date(run.grade.at) + ' ' + time(run.grade.at));
    add('0 new model calls · $0');
    add(run.manifest.results + '/' + run.id + '/' + run.grade.file);
    add('Evaluator · SHA-256', 'quiet');
    add(run.grade.evaluator);
    add('Grade · SHA-256', 'quiet');
    add(run.grade.digest);
    add('Original · ' + run.grade.original_rule, 'title');
  }
  if (run.manifest.exchange) {
    add('Agent · ' + run.manifest.exchange.producer);
    add('Agent identity and usage are self-reported.', 'quiet');
  }
  add(date(run.submitted_at));
  add('Submitted ' + time(run.submitted_at));
  add('Started   ' + time(run.started_at));
  add('Finished  ' + time(run.finished_at));
  add('Elapsed ' + elapsed(run.elapsed_seconds));
  add(run.total + ' jobs · Peak ' + run.peak + ' running');
  add((run.original_model_calls ?? run.model_calls) + (run.backend === 'archil-exec' ? ' confirmed model calls' : ' model calls'));
  if (run.manifest.hosted) {
    const mock = run.backend === 'intercepted';
    add(mock ? 'Simulated · No API calls' : 'Live · OpenAI Responses', 'title');
    add('Requested · gpt-6-luna · high');
    add(run.manifest.hosted.endpoint);
    add('Reserved attempts · ' + run.reserved_attempts);
    add('Distinct replies · ' + run.confirmed_replies);
    add('Unconfirmed · ' + run.unresolved_attempts, run.unresolved_attempts ? 'warning' : 'normal');
    if (run.unsent_attempts) add('Stopped before sending · ' + run.unsent_attempts);
    if (mock) add('Local test · $0.00');
    else {
      add('$' + (run.reserved_nano_usd / 1e9).toFixed(2) + ' reserved · $' + run.manifest.hosted.limit_usd + ' limit');
      add('Final billing unconfirmed.', 'quiet');
    }
    if (run.cancel_requested) add('Cancellation requested. Active calls may finish.', 'warning');
    const stop = run.events.findLast(event => event.state === 'stopped');
    if (stop) add(stop.detail, 'warning');
  }
  if (run.archil_sha) {
    add(run.execs + ' Archil calls · ' + run.units + ' units');
    add('Verified Disk receipt · SHA-256', 'accent');
    add(run.archil_sha);
  }
  add('Run ID', 'quiet');
  add(run.id);
  if (run.finished_at && run.status !== 'failed') {
    add('Receipt', 'accent');
    add(run.manifest.results + '/' + run.id + '/receipt.json');
  } else add(run.finished_at ? 'No receipt saved' : 'Receipt pending', 'warning');
  fileDetails(add, run.manifest);
}

function evidence(add, run, index) {
  const item = run.cases[index];
  const pair = run.jobs.slice(index * 2, index * 2 + 2);
  add('Source · ' + item.case_id, 'title');
  add(item.units + ' · ' + run.manifest.provenance, 'quiet');
  for (const line of pair.find(j => j.evidence)?.evidence || ['Waiting for verification']) add(line, 'accent');
  add(run.grade?.scope || run.manifest.display.scope);
  if (run.manifest.provenance === 'Custom data') add('Unverified source supplied by this file', 'warning');
  const primary = run.manifest.sources?.[index];
  if (primary) {
    add(primary.label, 'title');
    add(primary.url);
    if (item.source !== primary.url) add('Recorded task and answers', 'quiet');
  }
  if (item.source !== primary?.url) add(item.source);
  if (primary?.pdf_sha256) {
    add('Source PDF · SHA-256', 'quiet');
    add(primary.pdf_sha256);
  }
  for (const job of pair) {
    if (!job.citations) continue;
    const ignored = run.grade?.rule === 'refund-numbers-v1';
    const columnNote = strictColumnNote(run, job);
    const accepted = job.correct_cells + (columnNote ? ' accepted' : ' correct cells');
    add(job.variant + ' · ' + (ignored ? 'Unscored citations' : accepted), 'title');
    for (const citation of job.citations) add(citation);
    if (columnNote) add(columnNote, 'warning');
    const issues = job.citation_issues.filter(issue => !columnNote
      || (issue !== 'Wrong period' && issue !== 'Missing daily cells'));
    if (!ignored && issues.length) add(issues.join(', '), 'warning');
  }
  add(run.manifest.display.question);
}

function attempts(add, run, index) {
  add('Attempts · ' + short(run.id), 'title');
  interruption(add, run);
  const pair = run.jobs.slice(index * 2, index * 2 + 2);
  for (const job of pair) {
    add(job.variant + ' · ' + jobLabel(job), 'accent');
    if (job.record) {
      const r = job.record;
      if (r.provider) {
        const p = r.provider;
        add(origin({...run, grade: null}) + ' · ' + r.status);
        add('Requested · gpt-6-luna · high');
        add('Returned · ' + (p.model ?? 'Unconfirmed') + ' · ' + (p.effort ?? 'Unconfirmed'));
        add('Completion · ' + (p.completion ?? 'Unconfirmed'));
        add('Service · ' + (p.tier ?? 'Unconfirmed'));
        add(p.store === false ? 'Store · false' : 'Store · Unconfirmed');
        add('ID hash · ' + (p.id_sha256?.slice(0, 12) ?? 'Unconfirmed'));
        if (p.reason) add(p.reason, 'warning');
      } else {
        add('Self-reported · ' + r.status, 'quiet');
        add(r.producer);
      }
      if (r.started_at) add('Started   ' + time(r.started_at));
      if (r.finished_at) add('Finished  ' + time(r.finished_at));
      add('Input tokens · ' + (r.usage?.input_tokens ?? 'Unknown'));
      add('Output tokens · ' + (r.usage?.output_tokens ?? 'Unknown'));
      if (r.provider) {
        add('Reasoning · ' + (r.usage?.reasoning_tokens ?? 'Unknown'));
        add('Cached · ' + (r.usage?.cached_tokens ?? 'Unknown'));
        const bound = r.usage?.bound_nano_usd;
        if (run.backend === 'intercepted') add('Simulated usage · $0.00');
        else add('Est. upper cost · ' + (bound == null ? 'Unknown' : '$' + (bound / 1e9).toFixed(9)));
      } else {
        const cost = r.usage?.cost_microusd;
        add('Cost · ' + (cost == null ? 'Unknown' : '$' + (cost / 1e6).toFixed(6)));
      }
      add('Input SHA-256', 'quiet');
      add(r.input_sha256);
    }
    if (job.worker) {
      add('Worker ' + short(job.worker) + ' · ' + elapsed((job.end_ns - job.start_ns) / 1e9));
      add('Started   ' + time(job.start_ns / 1e6));
      add('Finished  ' + time(job.end_ns / 1e6));
      if (job.verifier) add('Verifier ' + short(job.verifier), 'accent');
    }
    for (const step of run.events.filter(e => e.slot != null && e.slot === job.slot)) {
      add(time(step.at) + '  ' + step.attempt + '  ' + step.state);
      if (step.detail) add(step.detail);
    }
    if (job.output_hash) {
      add('Output SHA-256', 'quiet');
      add(job.output_hash);
    }
  }
}

export function experimentView({page, history, selected, checkingSelection, path, plan, handoff, grade, rule, run, index, width, height, scroll, notice, busy, resized}) {
  const lines = [];
  const actions = [];
  function add(text, role = 'normal', clip = false) {
    for (const row of clip ? [fit(text, width)] : wrap(text, width)) lines.push({text: row, role});
  }
  const hint = text => actions.push(...wrap(text, width));
  if (page === 'checking') {
    add('Checking saved evidence…', 'quiet');
  } else if (page === 'home' && !history) {
    add('Opening saved runs…', 'quiet');
  } else if (page === 'home') {
    add('Run experiment', 'title');
    add((selected ? '  ' : '› ') + 'Choose YAML', selected ? 'normal' : 'selected');
    if (!history.length) {
      add('Preview a local file first. Nothing runs until you confirm.', 'quiet');
      add('');
      add('Try the offline example', 'accent');
      add('examples/experiments/sidework-experiment.yaml.example');
    } else {
      add('Saved runs', 'quiet');
      for (const item of history) {
        const current = selected === item.id;
        add(item.name, current ? 'title' : 'normal', true);
        const checking = current && checkingSelection;
        add(checking ? 'Checking saved evidence…' : coverage(item), current ? 'accent' : 'normal');
        const when = date(item.submitted_at).slice(0, -6) + ' ' + time(item.submitted_at).slice(0, 8);
        add((current ? '› ' : '  ') + short(item.id) + '  ' + when, current ? 'selected' : 'quiet', true);
        add(origin(item) + ' · ' + label(checking ? 'checking' : item.status), 'quiet', true);
      }
    }
    if (history.length) hint('↑↓ Select a saved run');
    hint(selected ? 'Enter View result · n New' : 'Enter Choose YAML · e Example');
  } else if (page === 'path' || page === 'answer-path') {
    add(page === 'path' ? 'Choose YAML' : 'Choose answers', 'title');
    add('Paste the path to a local file');
    add('');
    for (const row of pathRows(path, width)) add(row, 'accent', true);
    add('');
    add('Preview only · $0', 'quiet');
    hint('Enter Preview · Ctrl+U Clear');
  } else if (page === 'stale') {
    add('Inputs changed', 'title');
    add('This preview is out of date. No new job was started.');
    add('Refresh to check the files and reservation again.');
    hint('r Refresh preview · Esc Back');
  } else if (page === 'preview') {
    previewLines(add, plan);
    if (plan.inference) {
      if (hostedOffer(plan)) hint('Enter Review · d Details');
      else hint('r Refresh · d Details');
    }
    else if (plan.spec.compute.backend === 'archil-exec') {
      if (plan.availability?.ready) hint('Enter Review live · d Details');
      else hint('Needs reservation · d Details');
    } else hint('Enter Run locally · d Details');
    hint('x Export · i Import answers');
  } else if (page === 'export') {
    add('Export a task?', 'title');
    add(plan.spec.name);
    add(plan.jobs + ' assignments · local JSON', 'accent');
    add('Includes inputs, job IDs and answer format.');
    if (plan.spec.task !== 'word-count-v1' && plan.spec.variants.some(v => v.id === 'with-note')) {
      add('Includes the analyst note.');
    }
    add('No saved answers or grades.');
    add('0 model calls · No upload', 'accent');
    add('Save in ' + plan.spec.results.path + '/<run>/task.json');
    hint('Enter Save task · Esc Back');
  } else if (page === 'exported') {
    add('Task saved · ' + short(handoff.id), 'title');
    add('Give only task.json to your agent. Keep the original here.');
    for (const row of pathRows(handoff.path, width, false)) add(row, 'accent', true);
    add('Save answers in a separate folder.');
    add('See examples/experiments/exchange.md.');
    add('Task SHA-256', 'quiet');
    add(handoff.task_sha256);
    hint('i Import answers · ↑↓ Scroll');
  } else if (page === 'import') {
    add('Import answers?', 'title');
    add('User-supplied · ' + short(handoff.exchange.run), 'accent');
    add(handoff.exchange.producer);
    const complete = handoff.available === handoff.jobs;
    add(handoff.available + ' of ' + handoff.jobs + ' ready to grade', complete ? 'title' : 'warning');
    if (!complete) {
      const missing = handoff.jobs - handoff.received;
      const skipped = handoff.received - handoff.available;
      if (missing) add('Incomplete · ' + missing + ' missing', 'warning');
      if (skipped) add((missing ? '' : 'Incomplete · ') + skipped + ' without answers', 'warning');
    }
    add('One return per export.');
    add('Local · $0 · 0 model calls', 'accent');
    add('Agent costs unverified.');
    add('Check · ' + handoff.spec.grader, 'quiet');
    for (const row of pathRows(handoff.file, width, false)) add(row, 'normal', true);
    add('Return SHA-256', 'quiet');
    add(handoff.hashes.returned);
    hint('Enter Grade locally · ↑↓ More');
  } else if (page === 'authorize' && plan.inference) {
    if (!hostedOffer(plan)) {
      add('Offer unavailable', 'warning');
      hint('Esc Preview');
    } else {
      const simulated = plan.availability.mode === 'intercepted';
      add(simulated ? 'Simulate this pair?' : 'Send to OpenAI?', 'title');
      add('Luna High · ' + plan.case_ids.join(' · '), 'accent');
      if (simulated) {
        add('Local · Intercepted · $0.00');
        add('0 model calls · 0 retries');
        add('Two synthetic replies');
        add('Checks saved on this Mac.');
        add('No data leaves this Mac.');
      } else {
        add('api.openai.com · Responses');
        add('2 paid requests, 0 retries', 'warning');
        add('Limit $' + plan.inference.max_openai_usd + ' for the pair', 'warning');
        add('Sends prompt, public rows,');
        add('format and analyst note.');
        add('Reserved slots count toward the limit.');
      }
      add('Cancel stops unsent work. Active calls may finish.');
      add('Expires ' + time(plan.availability.expires * 1000), 'quiet');
      hint(simulated ? 'y Simulate · Esc Disarm' : 'y Send · Esc Disarm');
    }
  } else if (page === 'authorize') {
    add('Run live on Archil?', 'title');
    add(plan.case_ids.join(' · '), 'accent');
    add('Disk · ' + plan.spec.dataset.disk + ' · Qwen 2.5 7B');
    add('Limit $' + plan.cost_usd + ' including setup', 'warning');
    add(plan.model_calls + ' paid model jobs · 0 retries');
    add('Documents vs analyst note');
    add('Uploads prompt and public rows. Saves answers on Disk and this Mac.');
    if (plan.availability.checkpoint) add('Pauses after saving. Press u to verify.', 'warning');
    hint('y Run live · Esc Preview');
  } else if (page === 'files') {
    fileDetails(add, plan);
    hint('↑↓ Scroll · Esc Preview');
  } else if (run?.status === 'damaged') {
    add('Evidence unavailable', 'warning');
    add(coverage(run));
    if (run.manifest?.exchange && !run.started_at && !run.finished_at) {
      add('Check the task, returned file and reserved names. Keep existing evidence.');
    } else add(rule ? 'Restore the linked grade and original evidence.' : 'Restore the original receipt and outputs, then reopen.');
    add('Run ' + short(run.id), 'quiet');
    hint('Enter Check again');
    if (rule) hint('o Original grade');
  } else if (page === 'grade-review' && grade.unavailable) {
    add('Grade unavailable', 'warning');
    add(grade.rule, 'title');
    add('Restore the linked grade and its evaluator, or check the other rule.');
    hint(grade.rule === run.daily.rule ? '← Numbers only' : '→ Daily cells');
    hint('Enter Check again · Esc Back');
  } else if (page === 'grade-review') {
    add(grade.saved ? 'View saved grade?' : 'Change grading rule?', 'title');
    add('Run ' + short(run.id) + ' · ' + grade.graded + ' of ' + grade.total + ' graded');
    add(grade.original_rule, 'quiet');
    add('Original · ' + grade.original_passed + ' matched');
    add(grade.rule, 'accent');
    add(grade.scope);
    add((grade.saved ? 'Saved' : 'Preview') + ' · ' + grade.passed + ' matched', 'title');
    if (grade.graded < grade.total) add('Incomplete · Missing work stays ungraded.', 'warning');
    add('Keep the original grade.');
    add('Local · $0 · 0 model calls', 'accent');
    if (run.daily) hint(grade.rule === run.daily.rule ? '← Numbers only' : '→ Daily cells · Today vs today');
    hint(grade.saved ? 'Enter View saved grade' : 'Enter Save grade · Esc Back');
  } else if (page === 'grid') {
    grid(add, run, index, width, height);
    if (run.cases.length > 1) hint('↑↓ Select case');
    hint('Enter Inspect pair · d Details');
    if (run.grade) hint('o Original grade');
    else if (run.finished_at) hint(run.graded ? 'g Regrade/view · r New preview' : 'r New preview');
    else if (!canResume(run)) hint('x Cancel queued');
    else if (run.status === 'publishing') hint('u Save receipt');
    else if (run.manifest.hosted) hint('u Check saved · No retry');
    else if (reviewLiveResume(run, resized)) hint('u Review live · x Cancel');
    else if (savedPause(run)) hint('u Verify saved · x Cancel');
    else hint('x Cancel queued · u Resume');
  } else if (page === 'pair') {
    compare(add, run, index, width);
    hint(lines.length >= height ? '↑↓ More  s Source  a Attempts' : 's Source · a Attempts');
  } else if (page === 'source') {
    evidence(add, run, index);
    hint('↑↓ Scroll · Esc Pair');
  } else if (page === 'attempts') {
    attempts(add, run, index);
    hint('↑↓ Scroll · Esc Pair');
  } else if (page === 'details') {
    runDetails(add, run);
    hint('↑↓ Scroll · Esc Result');
  } else if (page === 'restart') {
    add('Continue on Archil?', 'title');
    add('Run ' + short(run.id) + ' · ' + label(run.status));
    add(run.name, 'title', true);
    add(run.manifest.case_ids.join(' · '), 'accent');
    add('Disk · ' + run.manifest.spec.dataset.disk + ' · Qwen 2.5 7B');
    for (const job of run.jobs) add(job.variant + ' · ' + label(job.state));
    add('Limit $' + run.manifest.cost_usd + ' including setup', 'warning');
    add('This can start paid work in the original run. Each worker has one attempt.');
    hint(run.status === 'queued' ? 'y Start queued · Esc Back' : 'y Continue · Esc Back');
  } else if (page === 'cancel') {
    add('Cancel queued jobs?', 'title');
    add('Keep saved answers. Active jobs can finish.');
    hint('y Cancel jobs · Esc Back');
  }
  const footer = busy ? [{text: busy, role: 'quiet'}] : actions.map(text => ({text, role: 'accent'}));
  if (notice) footer.unshift(...wrap(notice, width).slice(0, 3).map(text => ({text, role: 'warning'})));
  const billable = (page === 'authorize' && (!plan.inference || hostedOffer(plan))) || page === 'restart'
    || (page === 'grid' && run?.backend === 'archil-exec' && savedPause(run));
  // Never offer a paid key under a clipped warning, cost limit or job list.
  if (billable && lines.length + footer.length > height) {
    const explanation = page === 'authorize' && plan.inference && plan.availability.mode === 'intercepted'
      ? 'Enlarge the pane to review the simulation.' : 'Enlarge the pane to review paid work.';
    const rows = wrap(explanation, width).map(text => ({text, role: 'warning'}));
    return {rows: rows.slice(0, Math.max(0, height - 1)), footer: [{text: 'Esc Back', role: 'accent'}],
      last: 0, start: 0, paidReady: false};
  }
  const body = Math.max(1, height - footer.length);
  const focus = lines.findIndex(row => row.role === 'selected');
  const offset = page === 'home' ? Math.max(0, focus + 2 - body)
    : page === 'path' || page === 'answer-path' ? Math.max(0, lines.length - body - 1) : scroll;
  const last = Math.max(0, lines.length - body);
  const start = Math.min(last, Math.max(0, offset));
  return {rows: lines.slice(start, start + body), footer, last, start, paidReady: billable && !busy};
}
