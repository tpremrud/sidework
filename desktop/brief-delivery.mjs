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

export function briefLines(briefs) {
  const latest = briefs[0];
  if (!latest) return [];
  const lines = [outcome(latest), date(latest) + ' · ' + visibleText(latest.name)];
  if (latest.status !== 'ready') {
    const last = latest.last_good ?? briefs.find(brief => brief.topic === latest.topic && brief.status === 'ready');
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
  const count = changes.reduce((total, brief) =>
    total + (brief.status === 'ready' ? brief.new_count ?? 0 : 0), 0);
  if (count) return newArticles(count) + ' · Esc to list';
  if (latest.status === 'collecting') return outcome(latest);
  if (latest.status !== 'ready') return outcome(latest) + ' · Esc';
  return outcome(latest);
}

export function useBriefDelivery({briefs, active, detail}) {
  const [viewed, setViewed] = useState(briefs);
  useEffect(() => {
    if (briefs && (!viewed || (active && !detail))) setViewed(briefs);
  }, [briefs, active, detail, viewed]);
  return active && detail ? deliveryBadge(viewed, briefs) : '';
}
