import {fileURLToPath} from 'node:url';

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
