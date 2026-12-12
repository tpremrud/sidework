import {useEffect, useState} from 'react';
import stringWidth from 'string-width';
import {visibleText} from './job-client.mjs';

const graphemes = new Intl.Segmenter();
const stamp = new Intl.DateTimeFormat('en-US', {
  month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});

const day = new Intl.DateTimeFormat('en-US', {month: 'numeric', day: 'numeric'});
const time = new Intl.DateTimeFormat('en-US', {hour: '2-digit', minute: '2-digit', hourCycle: 'h23'});

function date(brief, format = stamp) {
  const value = new Date((brief.finished ?? brief.started) * 1000);
  return Number.isFinite(value.getTime()) ? format.format(value) : 'Unknown';
}

function quietCount(count) {
  return count ? count + ' known' : '0 found';
}

function newArticles(count) {
  return count + (count === 1 ? ' new article' : ' new articles');
}

function outcome(brief, compact = false) {
  if (brief.status === 'collecting') return 'Checking sources…';
  if (brief.status === 'interrupted') return 'Check interrupted';
  if (brief.status !== 'ready') return 'Collection failed';
  const {count, new_count: added} = brief;
  if (added == null) return count + (count === 1 ? ' source returned' : ' sources returned');
  if (!added) return (compact ? 'No new · ' : 'No new articles · ') + quietCount(count);
  if (count === added) return newArticles(added);
  return (compact ? added + ' new' : newArticles(added)) + ' · ' + count + ' found';
}

function history(briefs) {
  const older = briefs[0]?.unresolved;
  if (!Array.isArray(older)) return briefs;
  return briefs.concat(older.filter(b => b?.id && b.topic && b.name && failed(b)));
}

function currentChecks(briefs) {
  const latest = new Map();
  for (const brief of briefs) {
    if (!latest.has(brief.topic)) latest.set(brief.topic, brief);
  }
  return [...latest.values()];
}

function failed(brief) {
  return brief.status === 'failed' || brief.status === 'interrupted';
}

// Preserve the outcome and any previous coverage. Only the topic can shrink.
function topicLine(prefix, brief, width, suffix = '') {
  const name = visibleText(brief.name);
  let room = width - stringWidth(prefix + suffix);
  if (stringWidth(name) <= room) return prefix + name + suffix;
  let shown = '';
  for (const {segment} of graphemes.segment(name)) {
    room -= stringWidth(segment);
    if (room < 1) break;
    shown += segment;
  }
  return prefix + shown.trimEnd() + '…' + suffix;
}

function issue(brief, width, last) {
  const label = brief.status === 'failed' ? 'Failed' : 'Interrupted';
  const prior = last ? ' · ' + last.count + ' on ' + date(last, day) : '';
  return topicLine(label + ' · ', brief, width, prior);
}

function addedCount({count, new_count: added}) {
  return (count === added ? added : added + '/' + count) + ' new';
}

export function briefLines(briefs, {width = 30, compact = false} = {}) {
  const latest = briefs[0];
  if (!latest) return [];
  const current = currentChecks(history(briefs));
  const [problem, other] = current.filter(failed);
  const previous = check => check.last_good ?? briefs.find(b => b.topic === check.topic && b.status === 'ready');
  const quiet = latest.status === 'ready' && latest.new_count === 0;
  const earlier = latest.last_added ?? briefs.find(brief => brief.status === 'ready' && brief.new_count);
  // The badge counts all arrivals. A receipt describes just the topic named below it.
  const overlap = current.find(b => b.topic !== latest.topic && b.status === 'ready'
    && b.new_count && b.finished >= latest.started);
  function summary(short) {
    if (quiet && (current.length > 1 || earlier)) {
      return (short ? 'Latest · ' : 'Latest check · ') + quietCount(latest.count);
    }
    if (overlap && failed(latest) && !other) {
      const added = overlap.new_count + ' new';
      return short ? added + ' · ' + latest.status
        : topicLine(added + ' in ', overlap, width, ' · 1 ' + latest.status);
    }
    if (overlap && latest.status === 'ready' && latest.new_count) {
      return 'Latest · ' + (short ? addedCount(latest) : outcome(latest));
    }
    return outcome(latest, short);
  }
  const full = summary(false);
  const shorten = stringWidth(full) + (compact ? stringWidth('i Inbox · ') : 0) > width;
  const lines = [shorten ? summary(true) : full, topicLine(date(latest) + ' · ', latest, width)];
  if (problem && problem !== latest) {
    if (other) {
      lines.push(issue(problem, width, previous(problem)), issue(other, width, previous(other)));
      return lines;
    }
    lines.push(issue(problem, width));
  } else if (quiet && earlier) {
    lines.push(topicLine('Earlier ' + date(earlier, day) + ' · ' + addedCount(earlier) + ' · ', earlier, width));
  }
  const incomplete = problem || (latest.status === 'collecting' && latest);
  if (incomplete) {
    const last = previous(incomplete);
    if (last) {
      const count = last.count + (last.count === 1 ? ' link' : ' links');
      lines.push('Last good ' + count + ', ' + date(last, day) + ' ' + date(last, time));
    }
  }
  if (problem === latest && other) lines.push(issue(other, width, previous(other)));
  return lines;
}

export function deliveryBadge(viewed, briefs) {
  if (!viewed || !briefs) return '';
  const seen = new Map(history(viewed).map(brief => [brief.id, brief.status]));
  const changes = history(briefs).filter(brief => seen.get(brief.id) !== brief.status);
  const latest = changes[0];
  if (!latest) return '';
  const baseline = viewed.length ? viewed[0].delivery_total : 0;
  const count = baseline != null && latest.delivery_total != null
    ? Math.max(0, latest.delivery_total - baseline)
    : changes.reduce((total, brief) => total + (brief.status === 'ready' ? brief.new_count ?? 0 : 0), 0);
  const problems = currentChecks(changes).filter(failed);
  if (problems.length) {
    if (!count && problems.length === 1) return outcome(problems[0]) + ' · Esc';
    if (problems.some(b => b.status !== problems[0].status)) {
      return count ? count + ' new · failed + interrupted' : 'Failed + interrupted · Esc';
    }
    const label = problems[0].status;
    return (count ? count + ' new · ' : '') + problems.length + ' ' + label + ' · Esc';
  }
  if (count) return newArticles(count) + ' · Esc to list';
  return outcome(latest);
}

export function useBriefDelivery({briefs, active, detail}) {
  const [viewed, setViewed] = useState(briefs);
  useEffect(() => {
    if (briefs && (!viewed || (active && !detail))) setViewed(briefs);
  }, [briefs, active, detail, viewed]);
  return active && detail ? deliveryBadge(viewed, briefs) : '';
}
