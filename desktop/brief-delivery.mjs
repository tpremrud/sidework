import {useEffect, useState} from 'react';
import {visibleText} from './job-client.mjs';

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

function outcome(brief) {
  if (brief.status === 'collecting') return 'Checking sources…';
  if (brief.status === 'interrupted') return 'Check interrupted';
  if (brief.status !== 'ready') return 'Collection failed';
  const {count, new_count: added} = brief;
  if (added == null) return count + (count === 1 ? ' source returned' : ' sources returned');
  if (!added) return 'No new articles · ' + quietCount(count);
  return newArticles(added) + (count === added ? '' : ' · ' + count + ' found');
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

function issue(brief) {
  const label = brief.status === 'failed' ? 'Failed' : 'Interrupted';
  return label + ' · ' + visibleText(brief.name);
}

export function briefLines(briefs) {
  const latest = briefs[0];
  if (!latest) return [];
  const current = currentChecks(history(briefs));
  const [problem, other] = current.filter(failed);
  const quiet = latest.status === 'ready' && latest.new_count === 0;
  const earlier = latest.last_added ?? briefs.find(brief => brief.status === 'ready' && brief.new_count);
  const summary = quiet && (current.length > 1 || earlier)
    ? 'Latest check · ' + quietCount(latest.count)
    : outcome(latest);
  const lines = [summary, date(latest) + ' · ' + visibleText(latest.name)];
  if (problem && problem !== latest) {
    if (other) {
      for (const check of [problem, other]) {
        const last = check.last_good;
        lines.push(issue(check) + (last ? ' · ' + last.count + ' on ' + date(last, day) : ''));
      }
      return lines;
    }
    lines.push(issue(problem));
  } else if (quiet && earlier) {
    const added = earlier.new_count === earlier.count
      ? earlier.new_count + ' new' : earlier.new_count + '/' + earlier.count + ' new';
    lines.push('Earlier ' + date(earlier, day) + ' · ' + added + ' · ' + visibleText(earlier.name));
  }
  const incomplete = problem || (latest.status === 'collecting' && latest);
  if (incomplete) {
    const last = incomplete.last_good ?? briefs.find(brief => brief.topic === incomplete.topic && brief.status === 'ready');
    if (last) {
      const count = last.count + (last.count === 1 ? ' link' : ' links');
      lines.push('Last good ' + count + ', ' + date(last, day) + ' ' + date(last, time));
    }
  }
  if (problem === latest && other) lines.push(issue(other));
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
