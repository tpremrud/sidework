import React, {useEffect, useState} from 'react';
import {Box, Text, useInput, usePaste} from 'ink';
import {article} from './article.mjs';
import {ArticleImage} from './graphics.mjs';
import {maxLinkLength, normalizeLink, readLibrary, saveLink} from './library.mjs';
import {openOriginal} from './open-original.mjs';
import {rowText, wrapParagraph} from './text.mjs';

const h = React.createElement;
const localDate = new Intl.DateTimeFormat('en-US', {month: 'short', day: 'numeric', year: 'numeric'});
const accent = '#89c7b6';
const style = {
  title: {bold: true},
  label: {color: accent, bold: true},
  quiet: {dimColor: true},
  selected: {color: 'black', backgroundColor: accent, bold: true},
};

function linkTitle(url) {
  if (url === article.url) return article.title;
  const parsed = new URL(url);
  return parsed.host + (parsed.pathname === '/' ? '' : parsed.pathname) + parsed.search + parsed.hash;
}

function readShelf() {
  try {
    const {links, skipped} = readLibrary();
    return {links, warning: skipped ? `Skipped ${skipped} unreadable saved ${skipped === 1 ? 'link' : 'links'}.` : ''};
  } catch {
    return {links: [], warning: 'Saved links unavailable. Check the data directory.'};
  }
}

function line(text, kind, key) {
  return h(Text, {key, wrap: 'truncate-end', ...style[kind]}, text || ' ');
}

function Reader({url, savedAt, width, height, top, left}) {
  const [scroll, setScroll] = useState(0);
  const [openNote, setOpenNote] = useState('');
  const sample = url === article.url;
  const lines = [];
  function add(text, kind) {
    for (const part of wrapParagraph(text, width)) lines.push({text: part, kind});
  }
  add(sample ? article.title : rowText(new URL(url).host, width), 'title');
  add(sample ? `${article.publisher} · ${article.publishedAt}` : `Saved on this Mac · ${localDate.format(new Date(savedAt))}`, 'quiet');
  add('');
  let imageRow, imageHeight = 0;
  if (sample) {
    add(article.excerpt);
    add('');
    imageRow = lines.length;
    const captionRows = wrapParagraph(article.caption, width).length + wrapParagraph(article.credit, width).length;
    imageHeight = Math.min(10, Math.max(0, height - imageRow - captionRows - 3));
    if (imageHeight < 3) imageHeight = 0;
    for (let i = 0; i < imageHeight; i++) lines.push({graphic: true});
    add(article.caption);
    add(article.credit, 'quiet');
  } else {
    add('Only the link is saved. Open the original to read the article.');
  }
  add('');
  add(sample ? 'ORIGINAL  ·  bundled article' : 'ORIGINAL', 'label');
  add(url);
  const visible = Math.max(1, height - (openNote ? 1 : 0));
  const last = Math.max(0, lines.length - visible);
  const start = Math.min(scroll, last);
  useInput((input, key) => {
    if (key.ctrl || key.meta || key.eventType === 'release') return;
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    if (step) setScroll(value => Math.max(0, Math.min(last, Math.min(value, last) + step)));
    if (input === 'o') {
      openOriginal(url).then(() => setOpenNote('Opened original.'), () => setOpenNote('Could not open original. Use the link above.'));
    }
  });
  const screen = [];
  const imageStart = Math.max(start, imageRow ?? 0);
  const imageEnd = Math.min(start + visible, (imageRow ?? 0) + imageHeight);
  for (let i = start; i < Math.min(lines.length, start + visible); i++) {
    if (lines[i].graphic && i === imageStart) {
      screen.push(h(ArticleImage, {key: 'still', width, height: imageEnd - imageStart, top: top + i - start, left}));
      i = imageEnd - 1;
    } else {
      screen.push(line(lines[i].text, lines[i].kind, i));
    }
  }
  if (openNote) screen.push(h(Box, {key: 'status', marginTop: 'auto'}, line(openNote, 'quiet')));
  return h(Box, {width, height, flexDirection: 'column', overflow: 'hidden'}, screen);
}

export function exploreHelp({width, detail, editing}) {
  if (editing) return '↵ save  Esc cancel';
  if (detail && width < 32) return '↑↓ scroll  o open  Esc back';
  if (detail) return width < 55 ? '↑↓ scroll  o original  Esc back' : '↑↓ scroll   o open original   Esc back';
  return width < 55 ? '↑↓ select  ↵ read  a add' : '↑↓ select   Enter read   a add link';
}

export function Explore({active, detail, setDetail, editing, setEditing, width, height, top = 1, left = 1}) {
  const [shelf, setShelf] = useState({links: [], warning: ''});
  const [chosen, setChosen] = useState(null);
  const [draft, setDraft] = useState('');
  const [cursor, setCursor] = useState(0);
  const [notice, setNotice] = useState('');
  const [fieldError, setFieldError] = useState('');
  const links = shelf.links;
  const sampleSaved = links.some(link => link.url === article.url);
  const entries = sampleSaved ? links : [...links, {url: article.url}];
  const index = Math.max(0, entries.findIndex(entry => entry.url === chosen));
  const current = entries[index];
  const cols = Math.max(1, width);
  const rows = Math.max(1, height);

  useEffect(() => {
    if (active) {
      const next = readShelf();
      setShelf(next);
      setChosen(last => last === article.url || next.links.some(link => link.url === last) ? last : next.links[0]?.url || article.url);
    }
  }, [active]);

  function save(input) {
    let url;
    try { url = normalizeLink(input); } catch (error) { setFieldError(error.message); return; }
    try {
      const result = saveLink(url);
      setShelf(readShelf());
      setChosen(result.url);
      setNotice(result.added ? 'Saved on this Mac.' : 'Already in Saved.');
      setFieldError('');
      setEditing(false);
    } catch {
      const message = 'Save failed. Check the data directory and try again.';
      if (editing) setFieldError(message);
      else setNotice(message);
    }
  }

  function insert(input, newEditor = false) {
    const value = newEditor ? '' : draft;
    const at = newEditor ? 0 : cursor;
    if (value.length + input.length > maxLinkLength || /[\p{Cc}\p{Cf}]/u.test(input)) {
      setFieldError(`Paste a single URL, up to ${maxLinkLength} characters.`);
      return;
    }
    setDraft(value.slice(0, at) + input + value.slice(at));
    setCursor(at + input.length);
    setFieldError('');
  }

  usePaste(paste => {
    if (!editing) { setEditing(true); setDraft(''); setCursor(0); setNotice(''); }
    insert(paste.trim(), !editing);
  }, {isActive: active && !detail});

  useInput((input, key) => {
    if (key.tab || key.escape || key.eventType === 'release') return;
    if (editing) {
      if (key.return) return save(draft);
      if (key.home || (key.ctrl && input === 'a')) return setCursor(0);
      if (key.end || (key.ctrl && input === 'e')) return setCursor(draft.length);
      if (key.leftArrow) return setCursor(Math.max(0, cursor - 1));
      if (key.rightArrow) return setCursor(Math.min(draft.length, cursor + 1));
      if (key.backspace && cursor > 0) {
        setDraft(draft.slice(0, cursor - 1) + draft.slice(cursor));
        setCursor(cursor - 1);
      } else if (key.delete) {
        setDraft(draft.slice(0, cursor) + draft.slice(cursor + 1));
      } else if (key.ctrl && input === 'u') {
        setDraft(''); setCursor(0);
      } else if (input && !key.ctrl && !key.meta) insert(input);
      return;
    }
    if (key.ctrl || key.meta) return;
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    if (input === 'a') {
      setDraft(''); setCursor(0); setNotice(''); setFieldError(''); setEditing(true);
    } else if (step) {
      setNotice('');
      setChosen(entries[Math.max(0, Math.min(entries.length - 1, index + step))].url);
    } else if (key.return) {
      setNotice(''); setDetail(true);
    } else if (input === 's' && current.url === article.url && !sampleSaved) {
      save(article.url);
    }
  }, {isActive: active && !detail});

  if (!active) return null;
  if (detail) return h(Reader, {key: current.url, url: current.url, savedAt: current.savedAt, width: cols, height: rows, top, left});
  if (editing) {
    const offset = Math.max(0, cursor - Math.max(1, cols - 4));
    const leftPart = draft.slice(offset, cursor);
    const rightPart = draft.slice(cursor + 1, offset + Math.max(1, cols - 2));
    return h(Box, {width: cols, height: rows, flexDirection: 'column', overflow: 'hidden'},
      line('Save a reading link', 'title'),
      line('Paste an article URL.', 'quiet'),
      rows >= 7 && line(''),
      h(Text, {wrap: 'truncate-end'}, h(Text, {color: accent}, '› '), leftPart, h(Text, {inverse: true}, draft[cursor] || ' '), rightPart),
      fieldError && h(Text, {color: 'yellow'}, fieldError));
  }

  const shelfLines = [];
  const add = (text, kind) => shelfLines.push(line(text, kind, shelfLines.length));
  let selectionRow = 0;
  add('Reading list', 'title');
  add('');
  add(`SAVED  ·  ${links.length}`, 'label');
  if (!links.length && !shelf.warning) add('No saved links yet. Press a to add one.', 'quiet');
  for (const [i, item] of entries.entries()) {
    if (i === links.length) { add(''); add('INCLUDED ARTICLE', 'label'); }
    const selected = i === index;
    if (selected) selectionRow = shelfLines.length;
    add(rowText(`${selected ? '›' : ' '} ${linkTitle(item.url)}`, cols).padEnd(cols), selected ? 'selected' : undefined);
  }
  add('─'.repeat(Math.min(cols, 76)), 'quiet');
  if (current.url === article.url) {
    add(`${article.publisher} · ${article.publishedAt}`, 'quiet');
    if (!sampleSaved) add('s save this article', 'quiet');
  } else {
    add(`Saved on this Mac · ${localDate.format(new Date(current.savedAt))}`, 'quiet');
  }
  const status = notice || shelf.warning;
  const visible = Math.max(1, rows - (status ? 1 : 0));
  const start = Math.max(0, selectionRow - visible + 1);
  return h(Box, {width: cols, height: rows, flexDirection: 'column', overflow: 'hidden'},
    shelfLines.slice(start, start + visible),
    status && h(Box, {marginTop: 'auto'}, line(status, 'quiet')));
}
