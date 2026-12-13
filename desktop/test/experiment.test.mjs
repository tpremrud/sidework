import test from 'node:test';
import assert from 'node:assert/strict';
import stringWidth from 'string-width';
import {experimentHelp} from '../experiment.mjs';
import {experimentResult, experimentView} from '../experiment-view.mjs';

const stamp = '2026-12-12T08:01:36.210Z';
function fixture(count) {
  const ids = Array.from({length: count}, (_, i) => '2024-06-' + (12 + i));
  const variants = [{id: 'documents'}, {id: 'with-note'}];
  const manifest = {
    display: {labels: {count: 'Count'}, summary: 'count', scope: 'Only count the words.'},
    provenance: 'Synthetic control', case_ids: ids, jobs: count * 2, cost_usd: '0.00',
    spec: {
      name: 'Compare how two independent readers count words in a statement from Treasury',
      task: 'word-count-v1', grader: 'whitespace-count-v1', runner: 'score-saved-v1', variants,
      dataset: {path: './two local files with a long name/counts.jsonl'}, results: {path: './results'},
      compute: {max_parallel: 2, retries_per_job: 0, timeout_seconds: 15},
    },
  };
  return {
    id: '123456789', name: manifest.spec.name, backend: 'local', submitted_at: stamp,
    status: 'running', started_at: stamp, finished_at: null, graded: 0, total: count * 2, passed: 0,
    cases: ids.map(case_id => ({case_id, units: 'words'})), manifest,
    jobs: ids.flatMap((_, i) => variants.map((arm, j) => ({
      case_index: i, variant: arm.id, state: ['queued', 'running', 'recovering', 'failed'][(i * 2 + j) % 4],
    }))),
  };
}

function screen(run, width, options = {}) {
  const height = width === 30 ? 14 : 24;
  const {rows, footer} = experimentView({page: 'grid', width, height, index: 0, scroll: 0, run, ...options});
  assert.ok(rows.length + footer.length <= height);
  for (const row of [...rows, ...footer]) assert.ok(stringWidth(row.text) <= width, row.text);
  return [...rows, ...footer].map(r => r.text).join('\n');
}

for (const width of [30, 91]) {
  test('a late job never hides the selected pair or changes Enter at width ' + width, () => {
    const run = fixture(10);
    for (const state of ['queued', 'running', 'recovering', 'verifying', 'failed']) {
      run.jobs[0].state = state;
      const view = screen(run, width, {index: 9});
      assert.match(view, /› 2024-06-21/);
      assert.match(view, /Inspect pair/);
    }
    run.status = 'incomplete';
    run.finished_at = stamp;
    run.graded = 19;
    assert.match(screen(run, width), /Incomplete/);
    assert.equal(experimentResult(run).evidence, run.id);
    const partial = fixture(1);
    partial.finished_at = stamp;
    partial.status = 'incomplete';
    partial.graded = 1;
    partial.jobs[0].state = 'failed';
    partial.jobs[0].error = 'A conflicting file exists.';
    partial.jobs[1].state = 'complete';
    partial.jobs[1].reference = {count: 5};
    assert.match(screen(partial, width), /Inspect the failed job/);
  });
  test('demo, empty, one and long Unicode input are bounded at width ' + width, () => {
    const run = fixture(1);
    for (const n of [0, 1, 100]) {
      const history = Array.from({length: n}, (_, i) => ({...run, id: String(i), name: 'คำสั่ง ตรวจสอบ 王秀英'}));
      assert.match(screen(run, width, {page: 'home', history, selected: history.at(-1)?.id}), /Choose YAML|View result/);
    }
    const path = '/Projects/提案 週次/Review 👩🏽‍💻/Statements and results for the entire year/test.yaml';
    assert.match(screen(run, width, {page: 'path', path}), /test.yaml/);
    assert.doesNotMatch(experimentHelp({width}), /Move|Scroll|Select/);
    for (let i = 0; i <= width; i++) {
      const path = '/Library/long directory/' + 'p'.repeat(i) + '/sidework-experiment.yaml.example';
      const visible = screen(run, width, {page: 'path', path});
      assert.match(visible, /\.yaml\.example▏/);
      assert.doesNotMatch(visible, /^\/.{0,2}$/m);
      assert.ok(visible.replaceAll('\n', '').includes(path));
    }
    const preview = screen(run, width, {page: 'preview', plan: run.manifest});
    assert.match(preview, /0 model calls/);
    assert.match(preview, /Run locally/);
  });
}

for (const width of [30, 91]) {
  test('answer paths retain whitespace and partial work counts at ' + width, () => {
    const run = fixture(1);
    const path = '/Users/example/Projects/Monthly receipts/January & February/Returned answers.json';
    const handoff = {id: 'abc123', path, task_sha256: 'f'.repeat(64), file: path, jobs: 2, available: 1,
      received: 1, exchange: {run: 'aabbcc', producer: 'text-reader'}, hashes: {returned: 'b'.repeat(64)},
      spec: {grader: 'whitespace-count-v1'}};
    const saved = screen(run, width, {page: 'exported', handoff});
    assert.ok(saved.replaceAll('\n', '').includes(path));
    const preview = screen(run, width, {page: 'import', handoff});
    assert.match(preview, /1 of 2 ready/);
    assert.match(preview, /Incomplete · 1 missing/);
    const declined = screen(run, width, {page: 'import', handoff: {...handoff, available: 0, received: 2}});
    assert.match(declined, /0 of 2 ready to grade/);
    assert.match(declined, /2 without answers/);
    assert.doesNotMatch(declined, /0 missing/);
    const mixed = screen(run, width, {page: 'import', handoff: {...handoff, available: 0}});
    assert.match(mixed, /1 missing/);
    assert.match(mixed, /1 without answers/);
    assert.match(preview, /Enter Grade locally/);
    assert.doesNotMatch(preview, /Run live|Run locally/);
  });
}

test('wide markers respond to execution events, independently of match or miss', () => {
  const run = fixture(10);
  const a = screen(run, 91);
  assert.match(a, /😞/u);
  assert.match(a, /🏃/u);
  assert.match(a, /🔄/u);
  assert.match(a, /❌/u);
  for (const term of ['Queued', 'Running', 'Recovering', 'Failed', 'Saved']) assert.ok(a.includes(term));
  for (const job of run.jobs) job.state = 'saved';
  const b = screen(run, 91, {index: 9});
  assert.ok((b.match(/🫡/gu) || []).length >= 21);
  assert.ok(b.includes('› 2024-06-21'));
  const slim = screen(run, 30);
  assert.doesNotMatch(slim, /[😞🏃🔄❌🫡]/u);
  assert.match(slim, /documents\s+Saved/);
  run.finished_at = stamp;
  run.status = 'complete';
  run.graded = 20;
  for (const job of run.jobs) Object.assign(job, {state: 'complete', passed: false});
  for (const w of [30, 91]) assert.match(screen(run, w), /Done · Miss/);
});

for (const width of [30, 91]) {
  test('checkpoint, verified worker and separate grades stay visible at ' + width, () => {
    const run = fixture(1);
    run.backend = 'archil-exec';
    run.status = 'interrupted';
    run.model_calls = 2;
    run.events = [{state: 'paused_after_save'}];
    for (const j of run.jobs) j.state = 'saved';
    assert.match(screen(run, width), /u Verify saved/);
    for (const narrow of [26, 27, 28]) {
      const view = experimentView({page: 'grid', run, width: narrow, height: 16, index: 0, scroll: 0});
      assert.ok(view.paidReady);
      const text = view.rows.map(row => row.text).join(' ');
      assert.match(text, /documents\s+Saved/);
      assert.match(text, /with-note\s+Saved/);
      assert.match(text, /Paused before grading/);
      assert.match(text, /Paid check · \$0.00 run limit/);
    }
    run.events.push({state: 'complete'});
    run.status = 'complete';
    run.finished_at = stamp;
    run.graded = 2;
    run.peak = 2;
    for (const job of run.jobs) {
      Object.assign(job, {state: 'complete', passed: false, numbers_ok: false, evidence_ok: true, correct_cells: 6,
        worker: 'a'.repeat(64), verifier: 'b'.repeat(64), start_ns: 1e9, end_ns: 2e9,
        answer: {count: 55}, reference: {count: 5}, citations: ['row · today · 1']});
    }
    const pair = screen(run, width, {page: 'pair'});
    assert.match(pair, /Numbers ✗ · Evidence ✓/);
    assert.match(pair, /55/);
    assert.match(screen(run, width, {page: 'attempts'}), /Worker aaaaaa/);
    assert.match(screen(run, width, {page: 'attempts'}), /Verifier bbbbbb/);
  });
}

for (const width of [30, 91]) {
  test('same grades and common prefixes cannot obscure the selected case at ' + width, () => {
    const run = fixture(10);
    const variants = ['quarterly-reconciliation-a', 'quarterly-reconciliation-b'];
    run.manifest.spec.variants = variants.map(id => ({id}));
    run.cases.forEach((c, i) => { c.case_id = 'warehouse-emergency-audit-sample-' + String(i + 1).padStart(2, '0'); });
    run.jobs.forEach((j, i) => Object.assign(j, {
      variant: variants[i % 2], state: 'complete', passed: true, reference: {count: 5}, answer: {count: 5},
    }));
    Object.assign(run, {graded: 20, passed: 20, status: 'complete', finished_at: stamp});
    for (const index of [8, 9]) {
      const grid = screen(run, width, {index});
      assert.match(grid, /-a\s/);
      assert.match(grid, /-b\s/);
      assert.ok(grid.includes((index + 1) + '/10'), grid);
      const row = grid.split('\n').find(s => s.startsWith('›'));
      assert.ok(row.includes(index === 8 ? '-09' : '-10'), grid);
      const item = screen(run, width, {index, page: 'pair'}).replaceAll('\n', '');
      for (const text of [...variants, run.cases[index].case_id]) assert.ok(item.includes(text), item);
    }
    run.manifest.spec.variants = ['shared-aaa-identical-tail', 'shared-bbb-identical-tail'].map(id => ({id}));
    for (const [i, j] of run.jobs.entries()) j.variant = run.manifest.spec.variants[i % 2].id;
    const grid = screen(run, width, {index: 9});
    assert.ok(grid.includes('A·') && grid.includes('B·'));
  });
}

test('a graded job still awaiting publication is not announced as a saved result', () => {
  const run = fixture(1);
  run.graded = run.total;
  for (const w of [30, 91]) {
    assert.match(screen(run, w), /Saving checked result/);
    assert.doesNotMatch(screen(run, w), /2 of 2 graded/);
  }
});

test('hosted model preview discloses its own limit and cannot offer a run action', () => {
  const run = fixture(1);
  const plan = {...run.manifest, limits: {max_output_tokens: 8192},
    inference: {max_openai_usd: '0.10', estimated_cents: 2, reason: 'Disabled'}};
  for (const width of [30, 91]) {
    const preview = screen(run, width, {page: 'preview', plan});
    assert.match(preview, /OpenAI · Preview only/);
    assert.match(preview, /Luna High/);
    assert.match(preview, /0 model calls/);
    assert.match(preview, /OpenAI limit \$0.10/);
    assert.doesNotMatch(preview, /Run locally|Review live/);
  }
});

test('same-total misses and same-name runs stay distinguishable when narrow', () => {
  const run = fixture(1);
  run.manifest.display = {summary: 'amount', labels: {first: 'Base', second: 'Extra', amount: 'Total'}, scope: 'Numbers only.'};
  const reference = {first: 1244, second: 112, amount: 1356};
  for (const job of run.jobs) Object.assign(job, {reference, state: 'complete', passed: false,
    answer: {first: 1254, second: 102, amount: 1356}});
  for (const width of [30, 91]) {
    const pair = screen(run, width, {page: 'pair'});
    assert.match(pair, /1,244/);
    assert.match(pair, /112/);
    assert.match(pair, /1,254/);
    Object.assign(run, {status: 'complete', graded: 2, finished_at: stamp});
    const history = [run, {...run, id: 'fedcba987', submitted_at: '2026-12-12T08:01:55.100Z'}];
    const view = screen(run, width, {page: 'home', history, selected: run.id});
    assert.match(view, /\d{2}:\d{2}:36/);
    assert.match(view, /\d{2}:\d{2}:55/);
    assert.match(view, /2 of 2 graded · 0 matched\n› 123456/);
  }
});

for (const width of [30, 91]) {
  test('a completed miss labels the reference and exposes the full grading rule at ' + width, () => {
    const run = fixture(1);
    const scope = 'Check all three amounts and every cited daily row. Explanations are outside the grade.';
    run.manifest.display = {summary: 'amount', labels: {first: 'Base', second: 'Extra', amount: 'Total'}, scope};
    run.manifest.provenance = 'Public statements';
    Object.assign(run, {backend: 'archil-exec', graded: 2, status: 'complete', finished_at: stamp});
    run.cases[0].units = 'USD millions';
    for (const job of run.jobs) Object.assign(job, {
      state: 'complete', passed: false, numbers_ok: false, evidence_ok: false,
      reference: {first: 1244, second: 112, amount: 1356}, answer: {first: 1254, second: 112, amount: 1366},
    });
    const grid = screen(run, width);
    assert.match(grid, /Reference · Total 1,356/);
    assert.match(grid, /Live · Archil.*123456.*Complete/);
    assert.match(grid, /with-note\s+Done · Miss|Done · Miss\s+Done · Miss/);
    const top = screen(run, width, {page: 'pair'});
    assert.match(top, /USD millions/);
    assert.match(top, /1,366/);
    assert.match(top, /s Source.*a Attempts/);
    assert.match(top, /Public statements/);
    if (width === 30) {
      assert.match(top, /↑↓ More/);
      assert.doesNotMatch(top, /Check all/);
    }
    const bottom = screen(run, width, {page: 'pair', scroll: 999});
    assert.ok(bottom.replaceAll('\n', ' ').includes(scope), bottom);
    assert.match(bottom, /Live · Archil/);
  });
}

test('queued or interrupted live work is reviewed before starting a worker', () => {
  const run = fixture(1);
  run.backend = 'archil-exec';
  run.manifest.cost_usd = '1.20';
  for (const width of [30, 91]) {
    for (const status of ['queued', 'interrupted']) {
      run.status = status;
      assert.match(screen(run, width), /u Review live/);
      const review = screen(run, width, {page: 'restart'});
      assert.match(review, /Limit \$1.20/);
      assert.match(review, /paid work/);
      assert.match(review, status === 'queued' ? /y Start queued/ : /y Continue/);
    }
    run.status = 'running';
    assert.doesNotMatch(screen(run, width), /u Resume|u Review live/);
    assert.match(screen(run, width), /x Cancel queued/);
    run.status = 'publishing';
    assert.match(screen(run, width), /u Save receipt/);
    assert.doesNotMatch(screen(run, width), /Review live|Cancel/);
  }
});

test('a paid action requires the complete warning and scope on screen', () => {
  const run = fixture(1);
  run.backend = 'archil-exec';
  run.status = 'interrupted';
  const plan = run.manifest;
  plan.cost_usd = '1.20';
  plan.spec.compute.backend = run.backend;
  plan.spec.dataset.disk = 'demo';
  plan.availability = {ready: true, checkpoint: true};
  plan.model_calls = 2;
  for (const page of ['restart', 'authorize', 'grid']) {
    if (page === 'grid') {
      run.events = [{state: 'paused_after_save'}];
      for (const job of run.jobs) job.state = 'saved';
    }
    for (const [width, height] of [[26, 5], [30, 5], [30, 9], [34, 9], [30, 14], [91, 24]]) {
      const settings = {page, width, height, run, plan, index: 0, scroll: 0};
      const view = experimentView(settings);
      const frame = [...view.rows, ...view.footer].map(r => r.text).join('\n');
      assert.ok(view.rows.length + view.footer.length <= height);
      if (height < 10) {
        assert.doesNotMatch(frame, /y (Continue|Start queued|Run live)|u Verify saved/);
        assert.match(frame, /Enlarge/);
        assert.equal(view.paidReady, false);
      } else {
        assert.equal(view.paidReady, true);
        assert.match(frame, /paid/i);
        assert.match(frame, /\$1.20/);
        assert.match(frame, /2024-06-12/);
        if (page === 'restart') {
          assert.match(frame, /documents.*Queued/);
          assert.match(frame, /with-note.*Running/);
        }
      }
    }
  }
});

test('show safe run-level interruption reasons before selected attempts', () => {
  const run = fixture(1);
  run.backend = 'archil-exec';
  run.status = 'interrupted';
  run.events = [{state: 'started', slot: null}, {state: 'interrupted', slot: null, detail: 'Reservation expired'}];
  for (const [i, job] of run.jobs.entries()) Object.assign(job, {slot: i, state: 'saved', output_hash: 'e'.repeat(64)});
  for (const width of [30, 91]) {
    for (const page of ['grid', 'attempts']) {
      const frame = screen(run, width, {page});
      assert.match(frame, /Reservation expired/);
      assert.match(frame, /Last · 2 answers saved/);
    }
    run.events.at(-1).detail = 'sensitive provider details';
    const view = screen(run, width, {page: 'attempts'});
    assert.doesNotMatch(view, /sensitive/);
    assert.match(view, /Check reservation/);
    run.events.at(-1).detail = 'Reservation expired';
  }
});

test('an unknown recovery state alone cannot prove a call was sent', () => {
  const run = fixture(1);
  run.backend = 'archil-exec';
  run.status = 'interrupted';
  Object.assign(run.jobs[0], {state: 'unknown', slot: 0, attempt: 1});
  run.events = [{state: 'started', slot: null}, {state: 'starting', slot: 0, attempt: 1}];
  for (const width of [30, 91]) {
    const before = screen(run, width);
    assert.match(before, /Controller stopped/);
    assert.match(before, /Last · Controller started/);
    assert.doesNotMatch(before, /Call unconfirmed/);
    run.events.push({slot: 0, attempt: 1, state: 'unknown'});
    assert.match(screen(run, width), /Call unconfirmed/);
    run.events.pop();
  }
});

test('Responses distinguishes approval from preview and withholds clipped actions', () => {
  const run = fixture(1);
  const plan = {...run.manifest, limits: {max_output_tokens: 8192},
    inference: {enabled: true, max_openai_usd: '0.10', estimated_cents: 2, reason: 'Review required'}};
  for (const mode of ['live', 'intercepted']) {
    plan.availability = {ready: true, approval: '9'.repeat(32), expires: Date.now() / 1000 + 600, mode};
    for (const width of [26, 30, 31, 32, 34, 91]) {
      for (const height of [5, 9, 14, 24]) {
        const settings = {page: 'authorize', width, height, run, plan, index: 0, scroll: 0};
        const view = experimentView(settings);
        const frame = [...view.rows, ...view.footer].map(r => r.text).join('\n');
        assert.ok(view.rows.length + view.footer.length <= height);
        if (height < 10) {
          assert.equal(view.paidReady, false);
          assert.doesNotMatch(frame, /y Send|y Simulate/);
        } else {
          assert.ok(view.paidReady, frame);
          assert.match(frame, /Luna High/);
          assert.match(frame, /2024-06-12/);
          assert.match(frame, /0 retries/);
          assert.match(frame, /Esc Disarm/);
          if (mode === 'live') {
            assert.match(frame, /api\.openai\.com/);
            assert.match(frame, /2 paid requests/);
            assert.match(frame, /Limit \$0.10/);
            assert.match(frame, /public rows/i);
            assert.match(frame, /analyst note/i);
            assert.match(frame, /y Send/);
          } else {
            assert.match(frame, /0 model calls/);
            assert.match(frame, /y Simulate/);
            assert.doesNotMatch(frame, /y Send|2 paid requests/);
          }
        }
      }
    }
  }
  for (const state of [{mode: 'live', expires: 1}, {mode: 'unknown'}, {approval: null}, {ready: false}]) {
    const copy = {...plan, availability: {...plan.availability, ...state}};
    const preview = screen(run, 30, {page: 'preview', plan: copy});
    assert.doesNotMatch(preview, /Enter Review|Run locally/);
    assert.equal(experimentView({page: 'authorize', plan: copy, width: 91, height: 24, scroll: 0}).paidReady, false);
  }
});

test('a pending or partial hosted job exposes recovery and keeps charges separate from grades', () => {
  const run = fixture(1);
  run.backend = 'openai-responses';
  run.manifest.hosted = {mode: 'live', limit_usd: '0.10'};
  run.reserved_attempts = 1;
  run.confirmed_replies = 0;
  run.unresolved_attempts = 1;
  run.reserved_nano_usd = 50000000;
  run.events = [{state: 'running', slot: 0}];
  run.jobs[0].state = 'unknown';
  for (const width of [30, 91]) {
    run.status = 'running';
    assert.doesNotMatch(screen(run, width), /u Resume|u Check saved/);
    run.status = 'interrupted';
    const current = screen(run, width);
    assert.match(current, /u Check saved/);
    assert.match(current, /No retry/);
    assert.doesNotMatch(current, /Run live|Send|Continue/);
  }
  run.status = 'incomplete';
  run.finished_at = stamp;
  assert.match(screen(run, 30), /Incomplete · 0 of 2 graded/);
  assert.match(experimentResult(run).provenance, /Live · OpenAI/);
  run.backend = 'intercepted';
  assert.match(experimentResult(run).provenance, /Simulated/);
});

for (const width of [30, 91]) {
  test('lost replies and untouched work stay distinct at ' + width, () => {
    const run = fixture(1);
    Object.assign(run, {status: 'incomplete', finished_at: stamp, backend: 'intercepted',
      unresolved_attempts: 1, events: []});
    run.manifest.hosted = {};
    for (const attached of [false, true]) {
      Object.assign(run.jobs[0], {state: 'failed', error: 'Call unconfirmed. No retry.',
        record: attached ? {status: 'uncertain'} : undefined});
      Object.assign(run.jobs[1], {state: 'failed', error: 'Not sent',
        record: attached ? {status: 'unsent'} : undefined});
      const grid = screen(run, width);
      if (width === 30) {
        assert.match(grid, /documents\s+Unconfirmed/);
        assert.match(grid, /with-note\s+Not sent/);
      } else assert.match(grid, /2024-06-12\s+Unconfirmed\s+Not sent/);
      assert.match(grid, /No retry/);
      assert.match(grid, /r New preview/);
      assert.doesNotMatch(grid, /Done ·|Review before rerun/);
      const pair = screen(run, width, {page: 'pair'});
      assert.match(pair, /documents · Unconfirmed/);
      assert.match(pair, /with-note · Not sent/);
      assert.match(pair, /Call unconfirmed. No retry./);
      if (width === 91) assert.match(grid, /! Unconfirmed\s+– Not sent/);
    }
  });

  test('show the complete linked rule before any changed verdict at ' + width, () => {
    const run = fixture(1);
    run.grade = {scope: 'Issued total only. Ignore the EFT and check split.', rule: 'refund-issued-v1',
      saved: true, original_rule: 'refund-numbers-v1', graded: 2, total: 2, passed: 2, original_passed: 1};
    run.manifest.display = {labels: {eft: 'EFT', checks: 'Checks', issued: 'Issued'}, summary: 'issued'};
    run.cases[0].units = 'USD millions';
    run.jobs.forEach((job, i) => Object.assign(job, {state: 'complete', passed: true, original_passed: !!i,
      reference: {eft: 1290, checks: 66, issued: 1356}, answer: {eft: 1290, checks: i ? 66 : 0, issued: 1356}}));
    const saved = screen(run, width, {page: 'grade-review', grade: run.grade});
    assert.match(saved, /View saved grade\?/);
    assert.doesNotMatch(saved, /Change grading/);
    const pair = screen(run, width, {page: 'pair'});
    assert.match(pair, /check split\.[\s\S]*Was a miss/);
    assert.match(pair, /with-note · Match/);
    if (width === 30) assert.equal(pair.match(/Issued 1,356/g)?.length, 3);
  });
}

for (const width of [30, 91]) {
  test('a strict spelling miss keeps the real outcome and one provider name at ' + width, () => {
    const run = fixture(1);
    Object.assign(run, {status: 'complete', backend: 'openai-responses', finished_at: stamp, graded: 2, passed: 1});
    run.manifest.provenance = 'OpenAI · Luna High';
    run.manifest.spec.grader = 'refund-citations-v1';
    run.daily = {rule: 'refund-daily-case-v2', spelling_only: [1]};
    run.jobs.forEach((job, slot) => Object.assign(job, {slot, state: 'complete', passed: !slot, numbers_ok: true,
      evidence_ok: !slot, correct_cells: slot ? 0 : 6, citation_issues: slot ? ['Wrong period'] : [],
      answer: {count: 4}, reference: {count: 4}}));
    const pair = screen(run, width, {page: 'pair'});
    assert.match(pair, /with-note · Miss/);
    assert.match(pair, /Today vs today/);
    assert.match(pair, /Live · OpenAI · Luna High/);
    assert.doesNotMatch(pair, /Wrong period|OpenAI · OpenAI/);
    run.daily.spelling_only = [];
    const other = screen(run, width, {page: 'pair'});
    assert.doesNotMatch(other, /Today vs today/);
    if (width === 91) assert.match(other, /Wrong period/);
    run.jobs[1].numbers_ok = false;
    run.jobs[1].citations = ['II_BUS_EFT · Today · 224'];
    run.jobs[1].remaining_issues = [];
    const arithmetic = screen(run, width, {page: 'pair'});
    assert.match(arithmetic, /Numbers ✗/);
    assert.match(arithmetic, /Strict requires today/);
    assert.doesNotMatch(arithmetic, /Wrong period|Today vs today/);
    run.jobs[1].citations.push('II_IND_EFT · mtd · 1066');
    run.jobs[1].remaining_issues = ['Missing daily cells', 'Wrong period'];
    if (width === 91) {
      const mixed = screen(run, width, {page: 'pair'});
      assert.match(mixed, /Missing daily cells, Wrong period/);
      assert.match(mixed, /Strict requires today/);
    }
    const review = {page: 'grade-review', grade: {graded: 2, total: 2, passed: 2, original_passed: 1,
      original_rule: 'refund-citations-v1', rule: 'refund-numbers-v1', scope: 'All three amounts. Ignore citations.'}};
    assert.match(screen(run, width, review), /→ Daily cells/);
    delete run.daily;
    assert.doesNotMatch(screen(run, width, review), /→ Daily cells/);
  });
}
