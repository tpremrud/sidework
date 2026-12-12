import {fileURLToPath} from 'node:url';
import record from './articles/earthrise.json' with {type: 'json'};
import volcano from './articles/mutnovsky.json' with {type: 'json'};

export const article = {
  title: 'Why stars leave arcs',
  publisher: 'SideWork Field Notes',
  publishedAt: '2026-12-06',
  url: new URL('./articles/star-trails.html', import.meta.url).href,
  excerpt: 'Point a camera toward the north celestial pole and leave its shutter open. As Earth turns, stars trace arcs around a point that barely moves.',
  imagePath: fileURLToPath(new URL('./articles/star-trails.png', import.meta.url)),
  alt: 'Pale star trails curve above three mountain ridges.',
  caption: 'Star trails circle the north celestial pole.',
  credit: 'Illustration by SideWork.',
};


export const earthrise = {
  ...record,
  imagePath: fileURLToPath(new URL('./articles/earthrise.png', import.meta.url)),
};

export const mutnovsky = {
  ...volcano,
  imagePath: fileURLToPath(new URL('./articles/mutnovsky.png', import.meta.url)),
};

export function readingFor(value, saved) {
  if (value === article.url) return article;
  if (value === mutnovsky.url) return saved;
  const url = new URL(value);
  if (url.username || url.password) return;
  // Only tracking parameters and the document fragment can vary on this reviewed resource.
  if ([...url.searchParams.keys()].some(key => !key.startsWith('utm_'))) return;
  const page = url.origin + url.pathname.replace(/\/?$/, '/');
  if (page === earthrise.url) return earthrise;
}
