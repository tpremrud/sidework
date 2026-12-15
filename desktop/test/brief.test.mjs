import test from 'node:test';
import assert from 'node:assert/strict';
import stringWidth from 'string-width';
import {returnRows, selectedCard, resultCard, readSummaries, runIdentity} from '../brief-data.mjs';
import {middleText, wrapParagraph} from '../text.mjs';
import {visibleText} from '../job-client.mjs';

test('keep emoji joiners only inside the symbol without allowing terminal controls', () => {
  const answer = '👩‍💻'.repeat(12) + '合格';
  assert.deepEqual(wrapParagraph(visibleText(answer), 30, 2), [answer]);
  assert.equal(visibleText('x\u200dy\u202eZ\x1b'), 'x y Z');
  assert.equal(visibleText({toString:null}), '');
});

test('word wrapping keeps complete terminal cells, including the final verdict', () => {
  for (const sample of ['結果'.repeat(8)+'通過', 'e\u0301'.repeat(34), '👩‍💻'.repeat(19), '✅'.repeat(32)]) {
    for (const width of [7, 26, 30, 91]) {
      const lines = wrapParagraph(sample, width);
      assert.equal(lines.join(''), sample);
      assert.ok(lines.every(line => stringWidth(line) <= width && !/^[\p{M}\u200d]|\u200d$/u.test(line)));
      const preview = wrapParagraph(sample, width, 2);
      assert.equal(preview.length, Math.min(2, lines.length));
      if (lines.length > 2) assert.ok(preview[1].endsWith('…') && stringWidth(preview[1]) <= width);
      else assert.deepEqual(preview, lines);
    }
  }
  assert.deepEqual(wrapParagraph('one two three', 7), ['one two', 'three']);
  assert.deepEqual(wrapParagraph('one two three', 4, 2), ['one', 'two…']);
});

function run(id,status,sequence,kind='check',task='Right-wall test') {
  return {id,status,sequence,kind,project:'Snake',task};
}
test('a full reply can add text and events without changing the selected evidence', () => {
  const row = {...run('first','ready',1), attempt:1, snapshot:'source', files:['board.py']};
  const identity = runIdentity(row);
  assert.equal(runIdentity({...row, result:'OK', events:[]}), identity);
  for (const changed of [{root:'another'}, {backend:'local'}, {provenance:'recorded'}, {sequence:2},
    {attempt:2}, {files:[]}, {finished_at:'later'}, {artifact:'other'}, {source:'other'}, {snapshot:'new'}]) {
    assert.notEqual(runIdentity({...row, ...changed}), identity);
  }
});

test('skip ambiguous or unreadable rows without hiding an unrelated result', () => {
  const keep = run('first', 'ready', 1);
  const other = run('other', 'ready', 2);
  const invalid = [null, {id:'bad'}, {...other, files:{}}, {...other, task:{toString:null}},
    {...other, status:'PRIVATE_ERROR'}, {...other, finished_at:{toString:null}}, {...other, kind:'unrecognized'}];
  for (const bad of invalid) {
    assert.deepEqual(readSummaries([keep, bad]), {rows:[keep], skipped:true});
  }
  assert.deepEqual(readSummaries([keep, other, {...other, project:'Pond'}]), {rows:[keep], skipped:true});
  assert.deepEqual(readSummaries([keep]), {rows:[keep], skipped:false});
});

test('a missed recovery retains both runs even after a subsequent success',()=>{
  const runs=[run('m','failed',1),run('t','ready',2),run('w','ready',3)];
  const [card]=returnRows(runs,new Set(['m']));
  assert.equal(card.headline,'Right-wall test · recovered');
  assert.equal(card.previous.id,'m');
  assert.equal(card.run.id,'t');
  assert.equal(card.latest.id,'w');
  const [next]=returnRows(runs,new Set(card.ackIds));
  assert.equal(next.changed,false);
  assert.equal(next.headline,'Right-wall test · latest ready');
});
test('syncing does not unblock an invalid project check',()=>{
  const rows=returnRows([run('a','invalid',1),run('b','ready',2,'sync')],new Set(['a']));
  assert.equal(rows[0].headline,'Right-wall test · invalid');
  assert.equal(rows[1].headline,'Project sync · ready');
});

test('a successful retry of an acknowledged failure is shown as recovered once', () => {
  const failed = {...run('snake', 'failed', 1), attempt: 1};
  const [first] = returnRows([failed], new Set());
  const seen = new Set(first.ackIds);

  const queued = {...failed, status: 'queued'};
  const running = {...failed, status: 'running', attempt: 2};
  for (const retry of [queued, running]) {
    const [pending] = returnRows([retry], seen);
    assert.equal(pending.changed, false);
    assert.equal(pending.ackIds?.length ?? 0, 0);
  }

  const recovered = {...running, status: 'ready'};
  const [success] = returnRows([recovered], seen);
  assert.equal(success.headline, 'Right-wall test · recovered');
  assert.equal(success.changed, true);
  const [next] = returnRows([recovered], new Set([...seen, ...success.ackIds]));
  assert.equal(next.headline, 'Right-wall test · latest ready');
  assert.equal(next.changed, false);
});

test('selection tracks the task, keeps pending work distinct and never jumps to a different project', () => {
  const done = run('finished', 'ready', 1);
  const started = run('next', 'running', 2);
  const [pending, finished] = returnRows([done, started], new Set(['finished']));
  const unrelated = {...run('other', 'failed', 4), project:'Archive'};
  const next = {...started, status:'ready'};
  const later = run('later', 'running', 3);
  const rows = returnRows([next, unrelated, later], new Set());
  for (const choice of [pending, finished]) {
    assert.equal(selectedCard(rows, choice).id, 'next');
    assert.equal(selectedCard(returnRows([unrelated], new Set()), choice), undefined);
  }
  assert.equal(selectedCard(returnRows([done, later], new Set()), pending).id, 'later');
  for (const replacement of [{project:'Archive'}, {task:'Other'}, {snapshot:'changed'}, {root:'/other'}]) {
    const wrong = returnRows([{...next, ...replacement}], new Set());
    assert.equal(selectedCard(wrong, pending), undefined);
  }
});

test('return metadata separates recorded, live and queued work, with partial coverage and private errors', () => {
  const future = {...run('next','queued',2), backend:'archil'};
  assert.equal(resultCard(future).provenance, 'Queued · Archil');
  const active = {...future, status:'running'};
  assert.equal(resultCard(active).provenance, 'Live · Archil');
  assert.equal(resultCard({...active, provenance:'recorded'}).provenance, 'Recorded · Archil');
  assert.equal(resultCard({...future, status:'incomplete', checked:1, total:2}).outcome, '1 of 2 sources checked');
  const partial = {...future, status:'incomplete', checked:1, total:2};
  const evidence = {status:'incomplete', result:'River gauge at 12 m'};
  assert.equal(resultCard(partial, evidence).outcome, '1 of 2 sources checked');
  assert.equal(resultCard(partial, {...evidence, checked:0}).outcome, '0 of 2 sources checked');
  assert.equal(resultCard(partial, {...evidence, checked:3}).outcome, 'Result unavailable.');
  const invalid = resultCard(future, {status:'invalid',error:'Cannot verify accepted result: PRIVATE_FILE'});
  assert.equal(invalid.outcome, 'The saved result could not be verified.');
  assert.equal(invalid.action.label, 'View details');
});

test('long names retain a readable suffix without splitting a wide character or a combining mark', () => {
  for (const width of [15, 30, 91]) {
    const label = middleText('北'.repeat(90) + ' cafe\u0301', width);
    assert.ok(label.endsWith('cafe\u0301') && label.startsWith('北') && label.includes('…'));
    assert.ok(stringWidth(label) <= width);
  }
});
