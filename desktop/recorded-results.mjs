import {readPinned} from './recorded-file.mjs';

const traceHash = 'bd85ff0ff8224b90842c4a86e983176035c49de008cbd75c079ad05cace8f4a9';

export function readRestore() {
  try {
    const output = readPinned(new URL('./receipts/snake-restore.txt', import.meta.url), traceHash);
    return {events: output.trimEnd().split('\n')};
  } catch {
    return {error: 'Save trace missing or changed'};
  }
}

const snake = {
  id: 'recorded-game-restore', kind: 'recorded',
  headline: 'Snake · Score 1 restored',
  action: 'View restore result',
};
export const treasury = {
  id: 'recorded-treasury-handoff', kind: 'recorded',
  headline: 'Treasury · Two answers',
  action: 'Compare the workers',
};
export const recordedResults = [snake, treasury];

function restoreTrace(add, {events, error}, history) {
  if (error) {
    add('Snake · Trace unavailable', 'title');
    add(error, 'label');
    add('Restore the original snake-restore.txt in desktop/receipts, then retry.');
    return;
  }
  if (history) {
    add('Snake trace excerpt', 'title');
    add('Recorded · Dec 9, 2026', 'muted');
    add('');
    for (const event of events) {
      add(event, event.startsWith('Game saved') ? 'label' : undefined);
    }
    add('');
    add('Trace SHA-256', 'muted');
    add(traceHash, 'muted');
    add('Verifier revision 2e80e2b', 'muted');
    return;
  }
  add('Snake · Score 1 restored', 'title');
  add('Recorded on Archil · Dec 9');
  add('');
  add('Before     Move 2 · Score 1', 'label');
  add('Saved to Archil Disk');
  add('Sandbox stopped and restarted');
  add('');
  add('After      Move 2 · Score 1', 'label');
  add('Same board in a fresh browser');
  add('Play continued to move 3');
  add('');
  add('All 3 rounds matched', 'title');
  add('');
  add('How the save was tested', 'label');
  add('On Dec 9, 2026 the standalone Snake verifier compared the saved bytes with the file on Disk. After each restart, a new Chrome session loaded the exact board before the next move. Archil confirmed the final stop.');
  add('The trace records comparisons, not a playable board.', 'muted');
}

const billion = millions => '$' + (millions / 1000).toFixed(3) + 'B';
function difference(millions) {
  if (millions === 0) return 'Exact match';
  return billion(Math.abs(millions)) + (millions > 0 ? ' high' : ' low');
}

function cashCheck(add, {error, receipt, result}) {
  if (error) {
    add('Couldn’t check Treasury', 'title');
    add(error, 'label');
    add('');
    add('Restore the original files in desktop/receipts and retry.');
    add('No worker verdict available.', 'muted');
    return;
  }

  if (result) {
    add('Treasury · ' + billion(result.close), 'title');
    add('Checked on this Mac');
    add('With guide  ' + difference(result.runbookDifference), 'label');
    add('No guide    ' + difference(result.baselineDifference));
    add('');
    add('Dec 11, 2024 · Saved data', 'title');
    const amount = (label, v) => label.padEnd(16) + billion(v).padStart(10);
    add(amount('Opening', result.opening));
    add(amount('+ Deposits', result.deposits));
    add(amount('− Withdrawals', result.withdrawals));
    add(amount('Closing', result.close), 'label');
    add('');
    add('Statement & verifier agree.');
    add('');
  }
  add(result ? 'Recorded worker answers' : 'Treasury · Two answers', 'title');
  add('Recorded on Archil');
  if (!result) {
    add('');
    add('Which worker got the Dec 11, 2024 cash close right?');
  }
  add('');
  add('No guide         ' + billion(receipt.withoutRunbook));
  add('With guide       ' + billion(receipt.withRunbook));
  add('');
  add('The guide on Archil Disk', 'label');
  add('A fresh worker read the guide and recomputed the close without a model.');
  if (result) {
    add('');
    add('How they differed', 'label');
    add('The first worker used month-to-date detail, reversed the signs and left out debt. The guide specified daily totals including debt, deposits minus withdrawals.');
    add('Published close  ' + billion(receipt.publishedClose));
    add('Read-only check  ' + billion(receipt.verification.close));
    add('The verifier checked the saved instruction and independently summed the daily totals from read-only files.');
    add('Saved instruction', 'label');
    add(receipt.verification.operation);
    add('Your check compares saved values. It cannot authenticate an earlier cloud run.', 'muted');
    add('Verifier record SHA-256', 'muted');
    add(receipt.verification.originalSha256, 'muted');
    add('Trial revision 040ec0e', 'muted');
  }
}

export function recordedDetail(add, entry, check, history) {
  if (entry.id === snake.id) restoreTrace(add, check, history);
  else cashCheck(add, check);
}

export function recordedAction(entry, check) {
  if (entry.id === snake.id) return check.error ? 'Retry reading trace' : 'Compare Treasury answers';
  if (check?.error) return 'Retry local check';
  if (check?.result) return 'Recheck on this Mac';
  return 'Check both on this Mac';
}
