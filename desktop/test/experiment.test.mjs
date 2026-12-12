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
      assert.ok(visible.replaceAll('\n', '').includes(path));
    }
    const preview = screen(run, width, {page: 'preview', plan: run.manifest});
    assert.match(preview, /0 model calls/);
    assert.match(preview, /Run locally/);
  });
}
