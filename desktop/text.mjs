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
