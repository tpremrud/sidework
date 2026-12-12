import {rowText} from './text.mjs';

const labels = {
  ready: 'Ready to open', starting: 'Starting sandbox…', running: 'Private preview running',
  stopped: 'Sandbox stopped', error: 'Preview unavailable',
};
const sandboxId = /^[a-zA-Z0-9_-]{6,128}$/;
const sha256 = /^[a-f0-9]{64}$/;

function validEvent(event) {
  return typeof event?.phase === 'string' && (event.detail == null || typeof event.detail === 'string') &&
    typeof event.time === 'string' && Number.isFinite(Date.parse(event.time)) &&
    new Date(event.time).toISOString() === event.time &&
    (event.sandboxId == null || (typeof event.sandboxId === 'string' && sandboxId.test(event.sandboxId))) &&
    (event.sha256 == null || (typeof event.sha256 === 'string' && sha256.test(event.sha256)));
}

// Only the latest open can supply the verdict. A save match says nothing about a rendered board.
function restore(app, events) {
  if (!app.saveFile || !['running', 'stopped'].includes(app.status)) return;
  const start = events.findLastIndex(event => event.phase === 'Open requested');
  if (start < 1) return;
  const [stop, , launch, check, match, ready, ...later] = events.slice(start - 1);
  if (stop.phase !== 'Sandbox stopped' || !stop.sha256 || !stop.sandboxId || !launch?.sandboxId ||
      check?.phase !== 'Save checked before launch' || match?.phase !== 'Saved file restored' ||
      ready?.phase !== 'Private preview opened') return;
  const replaced = launch.sandboxId !== stop.sandboxId;
  if (launch.phase !== (replaced ? 'Sandbox launched' : 'Sandbox restarted')) return;
  const detail = app.saveFile + ' · SHA-256 ' + stop.sha256;
  const observation = events.slice(0, start - 1).findLast(event =>
    ['Save observed on Disk', 'Saved progress changed', 'Saved file restored'].includes(event.phase));
  if (!observation || observation.time > stop.time || observation.sandboxId !== stop.sandboxId ||
      observation.sha256 !== stop.sha256 || observation.detail !== detail) return;
  if ([check, match].some(event => event.sha256 !== stop.sha256 || event.detail !== detail)) return;
  if ([check, match, ready, ...later].some(event => event.sandboxId !== launch.sandboxId)) return;
  if (events.slice(start).some((event, i) => event.time < events[start + i - 1].time)) return;
  const final = app.status === 'stopped' ? later.pop() : null;
  if (app.status === 'stopped' && (final?.phase !== 'Sandbox stopped' ||
      final.sha256 !== (later.at(-1)?.sha256 || check.sha256))) return;
  if (later.some((event, i) => event.phase !== 'Saved progress changed' || !event.sha256 ||
      event.sha256 === (later[i - 1]?.sha256 || check.sha256) ||
      event.detail !== app.saveFile + ' · SHA-256 ' + event.sha256)) return;
  return {stop, check, replaced, advanced: later.length > 0};
}

export function appDetail(add, app, historyOpen) {
  add(rowText(app.name, 27), 'title');
  const events = app.events;
  if (!Array.isArray(events) || !events.every(validEvent)) {
    add('Invalid event in app history.', 'label');
    add('Save check unavailable.');
    return;
  }
  const result = restore(app, events);
  if (result) {
    add(result.replaced ? 'Same save · new sandbox' : 'Same save · same sandbox', 'label');
    add('Checked before app launch.');
    add(app.status === 'running' ? 'Live · Archil Disk' : 'Recorded · Archil Disk', 'muted');
    if (result.advanced) add('Progress saved again.');
  }
  const openIndex = events.findLastIndex(event => event.phase === 'Open requested');
  const incomplete = !result && events.slice(Math.max(0, openIndex)).some(event =>
    event.phase === 'Saved file restored' && event.sandboxId);
  if (incomplete) add('Restore check incomplete.', 'label');
  if (!historyOpen) {
    add(labels[app.status] || 'Checking sandbox…', result ? 'muted' : 'label');
    if (app.status === 'error') {
      const last = events.at(-1);
      const error = last?.phase === 'Sandbox stopped' ? events.at(-2) : last;
      if (error?.phase === 'Stop unconfirmed') add('Stop unconfirmed. Retry Stop app.');
      else if (error?.phase === 'Save lock held') add('Sandbox stopped. Retry Stop app to release the save.');
      else if (error?.phase === 'Preview unavailable' && error.detail) add(error.detail);
    } else if (app.saveFile && app.status === 'stopped' && !result && !incomplete &&
        events.at(-1)?.phase === 'Sandbox stopped' && events.at(-1).sha256) {
      add('Save found on Archil Disk.');
    }
    return;
  }
  add('Run history', 'label');
  if (result) {
    const {stop, check} = result;
    add('UTC · ' + (stop.time.slice(0, 10) === check.time.slice(0, 10)
      ? check.time.slice(0, 10) : stop.time.slice(0, 10) + ' to ' + check.time.slice(0, 10)), 'muted');
    const sameSuffix = result.replaced && stop.sandboxId.slice(-8) === check.sandboxId.slice(-8);
    add(stop.time.slice(11, 19) + ' stopped ' + (sameSuffix ? stop.sandboxId : stop.sandboxId.slice(-8)));
    add(check.time.slice(11, 19) + ' checked ' + (sameSuffix ? check.sandboxId : check.sandboxId.slice(-8)));
    add('Matching SHA-256', 'label');
    add(stop.sha256);
    add('');
  }
  if (!events.length) add('No sandbox events recorded yet.');
  for (const [index, event] of events.entries()) {
    const phase = incomplete && index >= openIndex && event.phase === 'Saved file restored'
      ? 'Restore not verified' : event.phase;
    add(phase + ' · ' + event.time.slice(11, 19) + ' UTC', 'label');
    if (event.detail) add(event.detail);
  }
}
