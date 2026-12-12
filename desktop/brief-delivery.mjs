import {useEffect, useState} from 'react';
import {visibleText} from './job-client.mjs';

const stamp = new Intl.DateTimeFormat('en-US', {
  month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});

function date(brief) {
  return stamp.format(new Date((brief.finished ?? brief.started) * 1000));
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
  if (!added) return 'No new articles · ' + (count ? count + ' known' : '0 found');
  return newArticles(added) + (count === added ? '' : ' · ' + count + ' found');
}

function currentChecks(briefs) {
  return briefs.filter((brief, index) => briefs.findIndex(b => b.topic === brief.topic) === index);
}

function failed(brief) {
  return brief.status === 'failed' || brief.status === 'interrupted';
}

export function briefLines(briefs) {
  const latest = briefs[0];
  if (!latest) return [];
  const current = currentChecks(briefs);
  const problem = current.find(failed);
  const quiet = latest.status === 'ready' && latest.new_count === 0;
  const earlier = latest.last_added ?? briefs.find(brief => brief.status === 'ready' && brief.new_count);
  const summary = quiet && (current.length > 1 || earlier)
    ? 'Latest check · ' + (latest.count ? latest.count + ' known' : '0 found')
    : outcome(latest);
  const lines = [summary, date(latest) + ' · ' + visibleText(latest.name)];
  if (problem && problem !== latest) {
    lines.push((problem.status === 'failed' ? 'Failed' : 'Interrupted') + ' · ' + visibleText(problem.name));
  } else if (quiet && earlier) {
    lines.push('Earlier · ' + earlier.new_count + ' added · ' + visibleText(earlier.name));
  }
  const incomplete = problem || (latest.status === 'collecting' && latest);
  if (incomplete) {
    const last = incomplete.last_good ?? briefs.find(brief => brief.topic === incomplete.topic && brief.status === 'ready');
    if (last) lines.push('Last good · ' + date(last));
  }
  return lines;
}

export function deliveryBadge(viewed, briefs) {
  if (!viewed || !briefs) return '';
  const seen = new Map(viewed.map(brief => [brief.id, brief.status]));
  const changes = briefs.filter(brief => seen.get(brief.id) !== brief.status);
  const latest = changes[0];
  if (!latest) return '';
  const baseline = viewed.length ? viewed[0].delivery_total : 0;
  const count = baseline != null && latest.delivery_total != null
    ? Math.max(0, latest.delivery_total - baseline)
    : changes.reduce((total, brief) => total + (brief.status === 'ready' ? brief.new_count ?? 0 : 0), 0);
  const problems = currentChecks(changes).filter(failed);
  if (problems.length) {
    if (!count && problems.length === 1) return outcome(problems[0]) + ' · Esc';
    const label = problems.every(b => b.status === 'interrupted') ? 'interrupted' : 'failed';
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
