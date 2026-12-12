import assert from 'node:assert/strict';
import {copyFile, cp, mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {pathToFileURL} from 'node:url';

async function setup(t) {
  const root = await mkdtemp(join(tmpdir(), 'recorded-snake-'));
  t.after(() => rm(root, {recursive: true, force: true}));
  for (const path of ['desktop/recorded-results.mjs', 'desktop/recorded-file.mjs', 'desktop/receipts/snake-restore.txt']) {
    await cp(new URL('../../' + path, import.meta.url), join(root, path));
  }
  const trial = join(root, 'snake/recovery/trial-3');
  await cp(new URL('../../snake/recovery/trial-3/', import.meta.url), trial, {recursive: true});
  const {readRecordedResults, readRestore, recordedDetail, recordedAction} =
    await import(pathToFileURL(join(root, 'desktop/recorded-results.mjs')));
  const [snake] = readRecordedResults();
  const render = (history = false) => {
    const rows = [];
    const check = readRestore();
    recordedDetail(line => rows.push(line), snake, check, history);
    return {text: rows.join('\n'), action: recordedAction(snake, check)};
  };
  return {trial, root, render};
}

test('Dec 12 replacement stays separate from the three Dec 9 restart rounds', async t => {
  const {render} = await setup(t);
  const {text, action} = render();
  assert.equal(action, 'Compare Treasury answers');
  assert.match(text, /Recorded on Archil · Dec 9[\s\S]+Sandbox stopped and restarted[\s\S]+All 3 rounds matched/);
  assert.match(text, /Recorded on Archil · Dec 12[\s\S]+New sandbox · same save/);
  assert.match(text, /paused board in 4.35 s/);
  assert.match(text, /Move 3 saved on Disk/);
  assert.match(text, /byte.*rejected/i);
  assert.match(text, /copy rejected$/);
  const {text: history} = render(true);
  assert.match(history, /Snake trace excerpt[\s\S]+Verifier revision 2e80e2b/);
  assert.match(history, /08:33:27.*fe2dd967[\s\S]+08:33:29.*8a3d6ca3/);
  assert.match(history, /3b11191da6fb6b65/);
  assert.match(history, /On Dec 9, 2026 the standalone Snake verifier[\s\S]+Recorded on Archil · Dec 12/);
});

test('missing or altered replacement files withhold only that result and recover on retry', async t => {
  const {trial, root, render} = await setup(t);
  function withheld() {
    for (const history of [false, true]) {
      const {text} = render(history);
      assert.match(text, history ? /Snake trace excerpt/ : /All 3 rounds matched/);
      assert.match(text, /Dec 12 check unavailable/);
      assert.doesNotMatch(text, /New sandbox · same save|4.35 s|3b11191d|fe2dd967|8a3d6ca3|Move 3 saved on Disk/);
    }
  }
  for (const file of ['trace.json', 'history.json', 'operations.ndjson', 'saved.json', 'restored.json',
    'next.json', 'rejected-copy.json', 'rejection.json']) {
    const path = join(trial, file);
    const original = await readFile(path);
    await rm(path);
    withheld();
    const changed = Buffer.from(original);
    changed[changed.length - 2] ^= 1;
    await writeFile(path, changed);
    withheld();
    await writeFile(path, original);
    assert.match(render().text, /New sandbox · same save/);
  }
  await copyFile(join(trial, 'rejected-copy.json'), join(trial, 'restored.json'));
  withheld();
  await rm(join(root, 'desktop/receipts/snake-restore.txt'));
  assert.equal(render().action, 'Retry reading trace');
  assert.doesNotMatch(render().text, /restored|same save/i);
});
