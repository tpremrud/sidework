import {readPinned} from './recorded-file.mjs';

const traceHash = 'bd85ff0ff8224b90842c4a86e983176035c49de008cbd75c079ad05cace8f4a9';

// The archived verifier wrote five events per round. Reject gaps or conflicting scores.
function readRounds(events) {
  if ((events.length - 2) % 5 !== 0 || !events[0]?.startsWith('Playable preview opened · ')) {
    throw new Error('Incomplete restore trace');
  }
  const rounds = [];
  for (let i = 1; i < events.length - 1; i += 5) {
    const [, number, score, move] = events[i].match(
      /^Game saved to Archil Disk · Round (\d+) · score (\d+) · move (\d+) · heading \w+$/,
    ) || [];
    const next = Number(move) + 1;
    if (Number(number) !== rounds.length + 1 ||
        events[i + 1] !== 'Sandbox stopped · Archil confirmed stopped' ||
        events[i + 2] !== 'Sandbox restarted · Same sandbox · new game server' ||
        events[i + 3] !== `Saved game restored · Round ${number} · score ${score} · exact board and revision matched` ||
        events[i + 4] !== `Play continued · Round ${number} · move ${next} · score ${score}`) {
      throw new Error('Inconsistent restore trace');
    }
    rounds.push({score, move, next});
  }
  if (!rounds.length || events.at(-1) !== 'Sandbox stopped · Sandbox is inactive') {
    throw new Error('Incomplete restore trace');
  }
  return rounds;
}

export function readRestore() {
  try {
    const output = readPinned(new URL('./receipts/snake-restore.txt', import.meta.url), traceHash);
    const events = output.trimEnd().split('\n');
    return {events, rounds: readRounds(events)};
  } catch {
    return {error: 'Save trace missing or changed'};
  }
}

const snake = {
  id: 'recorded-game-restore', kind: 'recorded',
};
export const treasury = {
  id: 'recorded-treasury-handoff', kind: 'recorded',
  headline: 'Treasury · Two answers',
  action: 'Compare the workers',
};
function snakeHeadline(rounds) {
  return rounds?.length ? 'Snake · Score ' + rounds[0].score + ' restored' : 'Snake · Trace unavailable';
}

export function readRecordedResults() {
  const {rounds} = readRestore();
  const action = rounds ? 'View restore result' : 'Retry reading trace';
  return [{...snake, headline: snakeHeadline(rounds), action}, treasury];
}

function restoreTrace(add, {events, rounds, error}, history) {
  if (!rounds?.length) {
    add(snakeHeadline(), 'title');
    add(error || 'Save trace incomplete', 'label');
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
  const first = rounds[0];
  const state = `Move ${first.move} · Score ${first.score}`;
  add(snakeHeadline(rounds), 'title');
  add('Recorded on Archil · Dec 9');
  add('');
  add('Before     ' + state, 'label');
  add('Saved to Archil Disk');
  add('Sandbox stopped and restarted');
  add('');
  add('After      ' + state, 'label');
  add('Same board · fresh context');
  add('Play continued to move ' + first.next);
  add('');
  add('All ' + rounds.length + ' rounds matched', 'title');
  add('');
  add('How the save was tested', 'label');
  add('On Dec 9, 2026 the standalone Snake verifier compared the saved bytes with the file on Disk. After each restart, a new Chrome browser context loaded the exact board before the next move. Archil confirmed the final stop.');
  add('The trace preserves the comparison results. To play a separate game, follow the live app instructions.', 'muted');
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
  add('Read-only verifier', 'label');
  add('A third worker read the guide on Archil Disk and recomputed the close without a model.');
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
