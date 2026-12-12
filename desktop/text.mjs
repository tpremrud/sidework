import stringWidth from 'string-width';

const graphemes = new Intl.Segmenter();

// Ink can only clip what fits on one row. Split on terminal cells before handing it a row.
export function wrapParagraph(text, width, limit = Infinity) {
  const columns = Math.max(1, width);
  if (text.length <= columns && stringWidth(text) <= columns) return [text];
  const lines = [];
  let line = '', used = 0;
  for (const {segment} of graphemes.segment(text)) {
    const cells = stringWidth(segment);
    if (line && used + cells > columns) {
      const space = segment === ' ' ? line.length : line.lastIndexOf(' ');
      const end = space > 0 ? space : line.length;
      const full = line.slice(0, end);
      if (lines.length + 1 === limit) {
        lines.push(rowText(full.trimEnd() + '…', columns));
        return lines;
      }
      lines.push(full);
      line = line.slice(end).trimStart();
      used = stringWidth(line);
    }
    if (!line && lines.length && !segment.trim()) continue;
    line += segment;
    used += cells;
  }
  if (line || !lines.length) lines.push(line);
  return lines;
}

export function middleText(text, width) {
  if (width < 3 || stringWidth(text) <= width) return rowText(text, width);
  const cells = Array.from(graphemes.segment(text), part => part.segment);
  // The last word or number often distinguishes otherwise identical tasks.
  let tail = '', room = Math.floor((width - 1) / 2);
  for (let i = cells.length - 1; i >= 0; i--) {
    room -= stringWidth(cells[i]);
    if (room < 0) break;
    tail = cells[i] + tail;
  }
  return rowText(text, width - stringWidth(tail)) + tail.trimStart();
}

export function rowText(text, width) {
  if (width < 1) return '';
  if (stringWidth(text) <= width) return text;
  let result = '', used = 0;
  for (const {segment} of graphemes.segment(text)) {
    used += stringWidth(segment);
    if (used >= width) break;
    result += segment;
  }
  return result.trimEnd() + '…';
}
