import {createHash} from 'node:crypto';
import {closeSync, constants, fstatSync, openSync, readFileSync} from 'node:fs';

const receipts = new URL('./receipts/', import.meta.url);
const inputHash = '0e4a8c891882e282c57f337b51275b88938a802e64d162b97fa751c75d6bebcc';
const receiptHash = '653a0d57f7347c53c12d9f2400383070fb0b84a43678672000fd6e0f394ce408';

// The two small bundled files are data. Never import, evaluate or follow a path from a receipt.
function readPinned(file, hash) {
  const fd = openSync(file, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile() || stat.size > 65536) throw new Error('Invalid file');
    const bytes = readFileSync(fd);
    if (createHash('sha256').update(bytes).digest('hex') !== hash) throw new Error('Changed file');
    return JSON.parse(bytes);
  } finally {
    closeSync(fd);
  }
}

function total(flow, kind) {
  const rows = flow.filter(row => row.account_type === 'Treasury General Account Total ' + kind);
  if (rows.length !== 1 || rows[0].transaction_type !== kind) throw new Error('Missing or duplicate total');
  return rows[0].transaction_today_amt;
}

// Compare both submissions to one independent calculation. All arithmetic is in whole USD millions.
export function reconcile(day, receipt) {
  const {opening, flow} = day;
  const {withoutRunbook, withRunbook, publishedClose, verification} = receipt;
  const deposits = total(flow, 'Deposits');
  const withdrawals = total(flow, 'Withdrawals');
  const close = opening + deposits - withdrawals;
  const delta = answer => answer - close;
  const amounts = [opening, deposits, withdrawals, close, withoutRunbook, withRunbook,
    publishedClose, verification.close, delta(withoutRunbook), delta(withRunbook)];
  if (day.target !== 'close' || receipt.date !== '2024-12-11' || receipt.units !== 'USD millions' ||
      receipt.inputSha256 !== inputHash || !amounts.every(Number.isSafeInteger) ||
      !verification.readOnly || verification.modelMounted !== false || !verification.distinctBoot) {
    throw new Error('Unexpected receipt');
  }
  return {
    opening, deposits, withdrawals, close,
    baselineDifference: delta(withoutRunbook),
    runbookDifference: delta(withRunbook),
    referenceMatches: close === publishedClose && close === verification.close,
  };
}

// Reopen on every request, including retries after a successful check. Never display a local path.
export function readTreasury(directory = receipts) {
  let part = 'Worker receipt';
  try {
    const receipt = readPinned(new URL('treasury-handoff.json', directory), receiptHash);
    part = 'Daily inputs';
    const day = readPinned(new URL('treasury-day.json', directory), inputHash);
    return {receipt, day};
  } catch (error) {
    const why = error.code === 'ENOENT' ? 'missing' : 'changed or unreadable';
    return {error: part + ' ' + why};
  }
}

export function checkTreasury(directory = receipts) {
  const saved = readTreasury(directory);
  if (saved.error) return saved;
  try {
    const result = reconcile(saved.day, saved.receipt);
    if (!result.referenceMatches) return {error: 'Published or replay total differs'};
    return {receipt: saved.receipt, result};
  } catch {
    return {error: 'Invalid statement or receipt'};
  }
}
