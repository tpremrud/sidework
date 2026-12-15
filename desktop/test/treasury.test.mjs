import test from 'node:test';
import assert from 'node:assert/strict';
import {copyFileSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {checkTreasury, readTreasury, reconcile} from '../treasury.mjs';

test('both actual answers are scored against the daily headings, in whole millions', () => {
  const {receipt, result} = checkTreasury();
  assert.deepEqual(result, {
    opening: 748309, deposits: 20665, withdrawals: 57620, close: 711354,
    baselineDifference: 133907, runbookDifference: 0, referenceMatches: true,
  });
  assert.equal(receipt.verification.close, result.close);
  assert.equal(receipt.publishedClose, result.close);
});

test('the calculation follows daily rows and each independent answer, even when their order flips', () => {
  const {day, receipt} = readTreasury();
  const deposits = day.flow.find(row => row.account_type.endsWith('Total Deposits'));
  deposits.transaction_mtd_amt = 99;
  assert.equal(reconcile(day, receipt).close, 711354);
  deposits.transaction_today_amt += 1;
  const result = reconcile(day, receipt);
  assert.equal(result.close, 711355);
  assert.equal(result.runbookDifference, -1);
  assert.equal(result.referenceMatches, false);
  receipt.withoutRunbook = result.close;
  assert.equal(reconcile(day, receipt).baselineDifference, 0);
  receipt.publishedClose = result.close;
  assert.equal(reconcile(day, receipt).referenceMatches, false, 'independent replay still differs');
  receipt.verification.close = result.close;
  assert.equal(reconcile(day, receipt).referenceMatches, true);
  deposits.transaction_today_amt = '20666';
  assert.throws(() => reconcile(day, receipt));
  day.flow.push(deposits);
  assert.throws(() => reconcile(day, receipt), /duplicate/);
  day.flow = [];
  assert.throws(() => reconcile(day, receipt), /Missing/);
});

test('every check rereads both files and rejects offsetting edits, missing or malformed data and links', t => {
  const root = mkdtempSync(join(tmpdir(), 'treasury-'));
  t.after(() => rmSync(root, {recursive: true, force: true}));
  const dir = pathToFileURL(root + '/');
  const inputs = new URL('treasury-day.json', dir);
  const receipt = new URL('treasury-handoff.json', dir);
  function restore(file) {
    copyFileSync(new URL('../receipts/' + file.pathname.split('/').at(-1), import.meta.url), file);
  }
  function failure(reason) {
    const result = checkTreasury(dir);
    assert.match(result.error, reason);
    assert.deepEqual(Object.keys(result), ['error']);
    assert.ok(!result.error.includes(root));
  }
  restore(inputs);
  failure(/receipt missing/);
  restore(receipt);
  assert.ok(checkTreasury(dir).result.referenceMatches);
  const original = readFileSync(inputs, 'utf8');
  writeFileSync(inputs, original.replace('20665', '20666').replace('57620', '57621'));
  failure(/inputs changed/);
  rmSync(inputs);
  failure(/inputs missing/);
  restore(inputs);
  writeFileSync(receipt, '{');
  failure(/receipt changed/);
  writeFileSync(receipt, 'x'.repeat(70000));
  failure(/receipt changed/);
  rmSync(receipt);
  symlinkSync(new URL('../receipts/treasury-handoff.json', import.meta.url), receipt);
  failure(/receipt changed/);
  rmSync(receipt);
  restore(receipt);
  assert.equal(checkTreasury(dir).result.close, 711354);
});
