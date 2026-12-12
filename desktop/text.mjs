import stringWidth from 'string-width';

const graphemes = new Intl.Segmenter();

// Materialize lines before clipping so long URLs remain readable in a narrow pane.
export function wrapParagraph(text, width) {
  const columns = Math.max(1, width);
  const lines = [];
  let rest = text;
  while (rest.length > columns) {
    const space = rest.lastIndexOf(' ', columns);
    const end = space > 0 ? space : columns;
    lines.push(rest.slice(0, end));
    rest = rest.slice(end).trimStart();
  }
  lines.push(rest);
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
