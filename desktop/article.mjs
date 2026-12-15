import {fileURLToPath} from 'node:url';
import record from './articles/earthrise.json' with {type: 'json'};
import volcano from './articles/mutnovsky.json' with {type: 'json'};
import summaries from './articles/summaries.json' with {type: 'json'};
import stringWidth from 'string-width';
import {wrapParagraph} from './text.mjs';

// These are original notes on five exact URLs. A related link stays link-only.
const notes = new Map(summaries.map(note => [note.url, {...note, summaryOnly: true}]));

const graphemes = new Intl.Segmenter();

// The reader needs every character. A truncated line loses text when paging.
export function readingLines(text, width) {
  if (/^[\x20-\x7e]*$/.test(text)) {
    const hash = text.lastIndexOf('#');
    if (text.length > width && /^https?:/.test(text) && hash > 0 && text.length - hash <= width) {
      return [...wrapParagraph(text.slice(0, hash), width), text.slice(hash)];
    }
    return wrapParagraph(text, width);
  }
  const lines = [];
  let line = '', used = 0;
  for (const {segment} of graphemes.segment(text)) {
    const cells = stringWidth(segment);
    if (line && used + cells > width) {
      const space = segment === ' ' ? line.length : line.lastIndexOf(' ');
      const end = space > 0 ? space : line.length;
      lines.push(line.slice(0, end));
      line = line.slice(end).trimStart();
      used = stringWidth(line);
      if (segment === ' ') continue;
    }
    line += segment;
    used += cells;
  }
  lines.push(line);
  return lines;
}

export const article = {
  title: 'Why stars leave arcs',
  publisher: 'SideWork Field Notes',
  publishedAt: '2026-12-06',
  url: new URL('./articles/star-trails.html', import.meta.url).href,
  body: [
    'Point a camera toward the north celestial pole and leave its shutter open. As Earth turns, stars trace arcs around a point that barely moves.',
    'Follow two trails in the illustration, one close to the center and one near the edge. Both turn through about the same angle. The outer star travels farther across the frame in the same time, so its streak looks longer.',
    'The ridges stay sharp because the camera stays fixed to the ground. They give the eye a still reference for the turning sky.',
  ],
  imagePath: fileURLToPath(new URL('./articles/star-trails.png', import.meta.url)),
  imageHash: 'c52fc9eae00cc8afccd1f6a88214ae1b553689eccee43ff53fda93c847677796',
  alt: 'Pale star trails curve above three mountain ridges.',
  caption: 'Star trails circle the north celestial pole.',
  credit: 'Illustration by SideWork.',
};


export const earthrise = {
  ...record,
  imagePath: fileURLToPath(new URL('./articles/earthrise.png', import.meta.url)),
  imageHash: '4adf9feb2be906fca87ddb93d7a090dd7e42b436bc72de3f479b2e575901b988',
};

export const mutnovsky = {
  ...volcano,
  imagePath: fileURLToPath(new URL('./articles/mutnovsky.png', import.meta.url)),
  imageHash: '0077cc1d7c752b3e8d2509ab08ba38cab6e365b152d3e6eb9734251fcdaca1b5',
};

export function usableSource(row) {
  if (typeof row?.url !== 'string' || !/^https?:\/\//i.test(row.url)) return false;
  if (row.fragment != null && typeof row.fragment !== 'string') return false;
  const link = row.fragment ? row.url + '#' + row.fragment : row.url;
  if (link.length > 8192 || /[\s\p{Cc}\p{Cf}\\]/u.test(link)) return false;
  const url = URL.parse(link);
  return Boolean(url && !url.username && !url.password);
}

export function readingFor(value, saved) {
  if (value === article.url) return article;
  if (value === mutnovsky.url) return saved;
  if (typeof value !== 'string') return;
  if (notes.has(value)) return notes.get(value);
  const page = value.split(/[?#]/, 1)[0];
  if (page !== earthrise.url && page !== earthrise.url.slice(0, -1)) return;
  const url = new URL(value);
  // Only tracking parameters and the document fragment can vary on this reviewed resource.
  if ([...url.searchParams.keys()].some(key => !key.startsWith('utm_'))) return;
  return earthrise;
}
