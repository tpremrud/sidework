import {article, earthrise, mutnovsky, readingFor, usableSource} from './article.mjs';

const ownerLink = Symbol('ownerLink');
const isEarthrise = row => readingFor(row.url) === earthrise;

export function originalLink(row) {
  if (row[ownerLink]) return row[ownerLink];
  return row.fragment ? row.url + '#' + row.fragment : row.url;
}

export function linkTitle(url) {
  if (url === mutnovsky.url) return mutnovsky.title;
  const reading = readingFor(url);
  if (reading) return reading.title;
  const parsed = new URL(url);
  return parsed.host + (parsed.pathname === '/' ? '' : parsed.pathname) + parsed.search + parsed.hash;
}

function previousSave({url, savedAt}) {
  const address = new URL(url);
  const fragment = url === article.url ? '' : address.hash.slice(1);
  if (url !== article.url) address.hash = '';
  return {url: address.href, title: linkTitle(url), saved: 1, first_seen: Date.parse(savedAt) / 1000, old: true, fragment};
}

// Only the reviewed Earthrise page can have separate discovery and owner URLs.
// An explicit import takes priority over an earlier file with the same anchor.
function reviewedRow(row, previous) {
  const recovered = row.recovered_original;
  if (row.saved && usableSource({url: recovered}) && readingFor(recovered) === earthrise) {
    return {...row, [ownerLink]: recovered};
  }
  if (!row.saved && previous) return {...row, saved: 1, [ownerLink]: originalLink(previous)};
  return row;
}

export function articleList(articles, links, briefs, filter) {
  const legacy = links.map(previousSave);
  const prior = legacy.find(isEarthrise);
  const stored = articles.find(row => row.saved && isEarthrise(row)) || articles.find(isEarthrise);
  const featured = stored || prior || {url: earthrise.url, title: earthrise.title, included: true};
  const all = new Map([[featured.url, featured]]);
  for (const saved of legacy) {
    if (!isEarthrise(saved) && !all.has(saved.url)) all.set(saved.url, saved);
  }
  if (!all.has(article.url)) all.set(article.url, {url: article.url, title: article.title, sample: true});
  for (const row of articles) {
    if (isEarthrise(row)) {
      all.set(row.url, reviewedRow(row, row === stored ? prior : null));
      continue;
    }
    const older = all.get(row.url);
    const inherited = older?.old && !row.saved && !row.dismissed && row.topics?.length > 0;
    const fragment = row.fragment || (inherited ? older.fragment : '');
    all.set(row.url, {...row, ...(inherited ? {saved: 1, old: true} : {}), fragment});
  }
  const entries = [...all.values()].filter(row => filter === 'Dismissed' ? row.dismissed
    : !row.dismissed && (filter === 'Inbox' || (filter === 'Saved' ? row.saved : row.is_read)));

  // Receipt order breaks ties when several topics publish in the same second.
  const ranks = new Map();
  for (const receipt of [...briefs, briefs[0]?.last_added]) {
    if (receipt?.status !== 'ready' || !Array.isArray(receipt.new_urls)) continue;
    for (const url of receipt.new_urls) {
      const row = all.get(url);
      if (row && !row.dismissed && !ranks.has(url)) ranks.set(url, ranks.size + 1);
    }
  }
  const [firstArrival] = ranks.keys();
  if (filter === 'Inbox' && firstArrival) {
    const rank = row => row.url === featured.url ? 0 : ranks.get(row.url) ?? Infinity;
    entries.sort((a, b) => rank(a) - rank(b));
  }
  return {all, entries, firstArrival};
}
