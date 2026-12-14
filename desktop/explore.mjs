import {existsSync} from 'node:fs';
import React, {useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {Box, Text, useInput, useIsScreenReaderEnabled, usePaste, useStdout} from 'ink';
import {article, earthrise, mutnovsky, readingFor, readingLines, usableSource} from './article.mjs';
import {articleList, bookmarkFor, linkTitle, originalLink} from './article-list.mjs';
import {useArticleRequests} from './article-requests.mjs';
import {ArticleImage, reviewedPng, supportsGraphics} from './graphics.mjs';
import {readLibrary, saveLink} from './library.mjs';
import {feed, wakeCollector, visibleText} from './job-client.mjs';
import {openOriginal} from './open-original.mjs';
import {positionFor, resumeLine} from './reading-position.mjs';
import {rowText} from './text.mjs';

const h = React.createElement;
const deliveryModule = new URL('./brief-delivery.mjs', import.meta.url);
const {briefLines, useBriefDelivery} = existsSync(deliveryModule)
  ? await import(deliveryModule)
  : {briefLines: () => [], useBriefDelivery: () => ''};
const localDate = new Intl.DateTimeFormat('en-US', {month: 'short', day: 'numeric', year: 'numeric'});
const accent = '#89c7b6';
const style = {
  title: {bold: true},
  label: {color: accent, bold: true},
  quiet: {dimColor: true},
  selected: {color: 'black', backgroundColor: accent, bold: true},
};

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

// Ink can deliver several keys before React commits the new focus.
function usePaneInput(active, onKey, onPaste) {
  const consumed = useRef(false);
  function endBatch() {
    consumed.current = true;
    queueMicrotask(() => { consumed.current = false; });
  }
  usePaste(text => {
    if (consumed.current) return;
    endBatch();
    onPaste?.(text);
  }, {isActive: active});
  useInput((input, key) => {
    if (key.eventType === 'release' || consumed.current) return;
    if (key.tab || key.escape) return endBatch();
    onKey(input, key, endBatch);
  }, {isActive: active});
}

function previewLayout(reading, {width, space, following, png, graphics}) {
  // Keep the next title within reach, then the credit before another title.
  const neighbors = Math.min(following, 2, Math.max(1, space - 2));
  const room = Math.max(0, space - neighbors);
  const measure = Math.min(width, 64);
  const parts = readingLines(visibleText(reading.summary), measure);
  if (reading.summaryOnly) {
    const count = Math.max(1, Math.min(width < 52 ? 3 : 5, room));
    const summary = parts.slice(0, count);
    if (parts.length > count) summary[count - 1] = rowText(summary[count - 1] + '…', measure);
    return {summary, caption: [], imageHeight: 0};
  }
  const credits = readingLines(reading.credit, width);
  const spare = room - credits.length - Math.min(3, parts.length);
  const photo = png && graphics && width >= 52 && spare >= 4;
  const imageHeight = photo ? Math.min(7, spare) : 0;
  const short = reading === earthrise
    ? (width < 28 ? 'NASA/Bill Anders' : 'Earthrise · NASA/Bill Anders')
    : 'NASA JSC · ISS069-E-71135';
  const caption = photo ? credits : room >= 2 ? [png ? short : 'Still unavailable.'] : [];
  const visible = Math.min(width < 52 ? 2 : 6, room - caption.length - imageHeight);
  const summary = parts.slice(0, visible);
  if (summary.length && parts.length > visible) {
    summary[visible - 1] = rowText(summary[visible - 1] + '…', measure);
  }
  return {summary, caption, imageHeight};
}

function useReaderNotice(active, width, update, delivery) {
  const [announced, setAnnounced] = useState('');
  const both = update && delivery && update + ' · ' + delivery;
  const sequential = active && both && both.length > width;
  useEffect(() => {
    if (!sequential) {
      setAnnounced('');
      return;
    }
    // At phone width give the article result one turn before restoring the brief.
    const timer = setTimeout(() => setAnnounced(update), 3500);
    return () => clearTimeout(timer);
  }, [sequential, update]);
  if (!both) return update || delivery;
  if (both.length <= width) return both;
  return announced === update ? delivery : update;
}

function Reader({active, articleRow, update, delivery, width, height, top, left}) {
  const {url} = articleRow;
  const savedAt = articleRow.first_seen * 1000;
  const {stdout} = useStdout();
  const screenReader = useIsScreenReaderEnabled();
  const {reading} = articleRow;
  const png = useMemo(() => active ? reviewedPng(reading) : null, [active, reading]);
  const positionUrl = reading === earthrise ? earthrise.url : url;
  const bookmark = useMemo(() => positionFor(positionUrl, reading), [positionUrl, reading]);
  const [position, setPosition] = useState(() => bookmark.load());
  const cursor = useRef(position);
  const [openNote, setOpenNote] = useState(position?.warning || '');
  const notice = useReaderNotice(active && !openNote, width, update, delivery);
  useEffect(() => {
    if (!openNote) return;
    const timer = setTimeout(() => setOpenNote(''), 2200);
    return () => clearTimeout(timer);
  }, [openNote]);
  const original = originalLink(articleRow);
  const lines = [];
  function add(block, text, kind, measure = width) {
    let offset = 0;
    for (const part of readingLines(text, measure)) {
      offset = text.indexOf(part, offset);
      lines.push({text: part, kind, block, offset});
      offset += part.length;
    }
  }
  const source = reading || (url === mutnovsky.url ? mutnovsky : null);
  if (!reading) add('availability', 'LINK ONLY', 'label');
  if (source) {
    add('title', source.title, 'title');
    add('byline', [source.publisher, source.publishedAt].filter(Boolean).join(' · '), 'quiet');
  } else {
    add('byline', new URL(url).host, 'quiet');
    if (articleRow.title && articleRow.title !== url && articleRow.title !== original) {
      add('title', visibleText(articleRow.title), 'title');
    }
  }
  const measure = Math.min(width, 64);
  let imageRow, imageHeight = 0;
  if (reading) {
    if (reading.byline) add('author', reading.byline, 'quiet', measure);
    if (reading.summary) add('summary-heading', reading.origin
      ? 'SUMMARY · ' + reading.origin.toUpperCase() + ' EXTRACT' : 'SIDEWORK SUMMARY', 'label');
    if (reading.summary) add('summary', reading.summary, undefined, measure);
    if (reading.body) {
      add('body-heading', reading === article ? 'FIELD NOTES' : 'NASA TEXT', 'label');
      add('p0', reading.body[0], undefined, measure);
    }
    if (reading.summaryOnly) {
      add('before-detail', '');
      add('detail', reading.detail, undefined, measure);
    } else {
      add('before-image', '');
      imageRow = lines.length;
      const graphics = supportsGraphics(stdout) && !screenReader;
      imageHeight = graphics && png ? Math.min(8, Math.max(0, height - 2)) : 0;
      for (let i = 0; i < imageHeight; i++) lines.push({graphic: true, block: 'image', offset: i});
      if (!imageHeight) add('image', (png ? '' : 'Still unavailable. ') + reading.alt, 'quiet', measure);
      add('caption', reading.caption, undefined, measure);
      add('credit', reading.credit, 'quiet', measure);
    }
    for (let i = 1; i < (reading.body?.length ?? 0); i++) {
      add('before-p' + i, '');
      if (reading === earthrise) add('caption-heading', 'Original Caption', 'title');
      add('p' + i, reading.body[i], undefined, measure);
    }
  } else {
    if (articleRow.published) add('published', 'Published ' + visibleText(articleRow.published));
    if (savedAt && Number.isFinite(new Date(savedAt).valueOf())) add('added', 'Added ' + localDate.format(new Date(savedAt)));
    if (Array.isArray(articleRow.topics) && articleRow.topics.length) add('topics', 'Topics · ' + articleRow.topics.map(visibleText).join(', '));
    add('hint', 'Open the publisher to read the article.');
  }
  add('before-original', '');
  add('original-heading', reading === article ? 'ORIGINAL  ·  bundled article' : 'ORIGINAL', 'label');
  if (reading?.summaryOnly) add('original-title', reading.originalTitle, undefined, measure);
  if (reading !== article) add('original', original);
  const visible = Math.max(1, height - 1);
  const last = Math.max(0, lines.length - visible);
  const start = Math.min(resumeLine(lines, position), last);
  usePaneInput(active, (input, key, endBatch) => {
    if (key.ctrl || key.meta) return;
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    const delta = key.pageDown ? visible : key.pageUp ? -visible : step;
    if (delta || key.home || key.end) {
      const from = Math.min(resumeLine(lines, cursor.current), last);
      const next = key.home ? 0 : key.end ? last : Math.max(0, Math.min(last, from + delta));
      if (next === from && delta) return;
      const {block, offset} = lines[next];
      cursor.current = {block, offset};
      setPosition(cursor.current);
      try {
        bookmark.save(cursor.current);
        setOpenNote('');
      } catch {
        setOpenNote('Position not saved.');
      }
    }
    if (input === 'o' && key.eventType !== 'repeat') {
      endBatch();
      openOriginal(original).then(() => setOpenNote('Opened original.'), () => setOpenNote('Open failed. See link at end.'));
    }
  });
  if (!active) return null;
  const screen = [];
  const imageStart = Math.max(start, imageRow ?? 0);
  const imageEnd = Math.min(start + visible, (imageRow ?? 0) + imageHeight);
  for (let i = start; i < Math.min(lines.length, start + visible); i++) {
    if (lines[i].graphic && i === imageStart) {
      screen.push(h(ArticleImage, {key: 'still', png, alt: reading.alt, width, height: imageEnd - imageStart, top: top + i - start, left}));
      i = imageEnd - 1;
    } else {
      screen.push(line(lines[i].text, lines[i].kind, i));
    }
  }
  const progress = last ? `${start + 1}–${start + visible} of ${lines.length}` : '';
  const label = start && reading && width > reading.title.length + progress.length + 3
    ? reading.title + ' · ' + progress : progress;
  screen.push(h(Box, {key: 'status', marginTop: 'auto'},
    line(openNote || notice || label, notice && !openNote ? 'label' : 'quiet')));
  return h(Box, {width, height, flexDirection: 'column', overflow: 'hidden'}, screen);
}

const empty = {articles:[], topics:[], briefs:[], suggested:[], catalog:[]};
const intervals = ['daily','weekly','hourly'];

function validBrief(brief) {
  const time = brief?.finished ?? brief?.started;
  return Number.isFinite(time) && Number.isFinite(new Date(time * 1000).valueOf())
    && (brief.status !== 'ready' || (Number.isSafeInteger(brief.count) && brief.count >= 0
      && (brief.new_count == null || (Number.isSafeInteger(brief.new_count)
        && brief.new_count >= 0 && brief.new_count <= brief.count))));
}

function snapshot(data) {
  if (!Object.keys(empty).every(key => Array.isArray(data?.[key]))
    || !data.briefs.every(brief => validBrief(brief) && (!brief.last_good || validBrief(brief.last_good)))
    || !data.topics.every(topic => typeof topic?.name === 'string')
    || ![...data.suggested, ...data.catalog].every(name => typeof name === 'string')) {
    throw new Error('Invalid reading list');
  }
  const articles = data.articles.filter(usableSource);
  const skipped = data.articles.length - articles.length;
  return {...data, articles, warning: skipped ? 'Skipped ' + skipped + ' invalid ' + (skipped === 1 ? 'link.' : 'links.') : ''};
}

export function exploreHelp({width, detail, editing}) {
  if (editing) return 'Enter confirm · Esc cancel';
  if (detail && width < 28) return '↑↓ · o original · Esc';
  if (detail) return width < 36 ? '↑↓ scroll · o original · Esc' : '↑↓ scroll · o original · Esc back';
  return width < 55 ? 'Tab switch · q quit' : '';
}

export function Explore({active, detail, setDetail, editing, setEditing, width, height, top=1, left=1}) {
  const [state,setState] = useState(empty);
  const [legacy,setLegacy] = useState({links:[],warning:''});
  const [screen,setScreen] = useState('articles');
  const [chosen,setChosen] = useState('');
  const [opened,setOpened] = useState(null);
  const [chosenTopic,setChosenTopic] = useState('');
  const [cadence,setCadence] = useState('daily');
  const [filter,setFilter] = useState('Inbox');
  const [draft,setDraft] = useState('');
  const [notice,setNotice] = useState('');
  const {contents, reload, readerUpdate, fetchNote, pending, canRequest,
    summaryState, retrieve, makeSummary} = useArticleRequests();
  const [busy,setBusy] = useState(false);
  const changing = useRef(false);
  const marking = useRef(new Map());
  const imports = useRef(Promise.resolve());
  const [waitingForSave, setWaitingForSave] = useState(false);
  const editor = useRef(0);
  const editInRead = useRef(false);
  useLayoutEffect(() => { if (!editing) editor.current++; }, [editing]);
  const request = useRef(0);
  const visible = useRef(active);
  const [listReady, setListReady] = useState(false);
  const [listError, setListError] = useState('');
  useLayoutEffect(() => {
    visible.current = active;
    if (!active) {
      request.current++;
      setListReady(false);
    }
  }, [active]);
  const refresh = useCallback(async () => {
    if (!visible.current) return;
    const id = ++request.current;
    try {
      const data = await feed(['list']);
      if (request.current !== id) return;
      setState(snapshot(data));
      reload();
      setListError('');
      setWaitingForSave(false);
      return true;
    } catch {
      if (request.current !== id) return;
      setListError('Could not refresh list.');
    } finally {
      if (request.current === id) setListReady(true);
    }
  }, [reload]);
  useEffect(() => {
    if (!active) return;
    let polling = false;
    setLegacy(readShelf());
    async function update() {
      if (polling || changing.current) return;
      polling = true;
      await refresh();
      polling = false;
    }
    update();
    const timer=setInterval(update,3500);
    return () => clearInterval(timer);
  },[active, refresh]);
  async function change(fn) {
    if (changing.current) return;
    changing.current = true;
    setBusy(true);
    try {
      const done = await fn();
      let refreshed = await refresh();
      if (done && !refreshed && visible.current) refreshed = await refresh();
      done?.(refreshed);
    } catch (error) {
      setNotice(visibleText(error.message));
    } finally {
      changing.current = false;
      setBusy(false);
    }
  }
  const {all, entries, firstArrival} = articleList(state.articles, legacy.links, state.briefs, filter);
  const latest = !listError && state.briefs[0];
  const inboxRoute = Boolean(filter !== 'Inbox' && firstArrival);
  const receipts = listError ? [] : briefLines(state.briefs, {width, compact: inboxRoute});
  const delivery = useBriefDelivery({briefs: state === empty ? null : state.briefs, active, detail});
  const quietBrief = latest?.status === 'ready' && (latest.new_count ?? latest.count) === 0;
  const savedPreview = filter === 'Inbox' && quietBrief
    ? entries.find(item => item.saved && readingFor(item.url, contents)) || entries.find(item => item.saved)
    : null;
  const selected = entries.find(item => bookmarkFor(item)?.href === chosen)
    || entries.find(item => item.url === chosen) || savedPreview || entries[0];
  const focused = bookmarkFor(selected)?.href || selected?.url;
  const target = selected && originalLink(selected);
  const openAttempt = useRef(0);
  const [openFeedback, setOpenFeedback] = useState('');
  useLayoutEffect(() => {
    openAttempt.current++;
    setOpenFeedback('');
  }, [active, detail, editing, filter, screen, target]);
  useEffect(() => {
    if (!openFeedback) return;
    const timer = setTimeout(() => setOpenFeedback(''), 2400);
    return () => clearTimeout(timer);
  }, [openFeedback]);
  useLayoutEffect(() => {
    if (active && listReady && !detail && !editing && !waitingForSave && screen === 'articles'
        && focused && focused !== chosen) setChosen(focused);
  }, [active, listReady, detail, editing, waitingForSave, screen, focused, chosen]);
  const reading = readingFor(focused, contents);
  const {stdout} = useStdout();
  const screenReader = useIsScreenReaderEnabled();
  const graphics = supportsGraphics(stdout) && !screenReader;
  const showPreview = active && !detail && !editing && listReady && screen === 'articles' && reading?.summary;
  const previewPng = useMemo(() => showPreview ? reviewedPng(reading) : null, [showPreview, reading?.imageHash]);
  const eligible = selected?.url === mutnovsky.url && !reading && filter !== 'Dismissed';
  const articleIndex=entries.indexOf(selected);
  const savedNames = new Set(state.topics.map(t => t.name.toLowerCase()));
  const suggestions = [...new Set([...state.suggested, ...state.catalog])]
    .filter(name => !savedNames.has(name.toLowerCase()));
  const names = [...state.topics.map(t => t.name), ...suggestions];
  const topic=names.find(n=>n===chosenTopic) || names[0];
  const storedTopic = state.topics.find(t => t.name === topic);
  const subscription = storedTopic?.enabled ? storedTopic : null;
  function importInOrder(input) {
    const next = imports.current.then(() => feed(['import'], input));
    imports.current = next.catch(() => {});
    return next;
  }
  async function feedback(action) {
    if(!selected)return;
    if (action !== 'read') await marking.current.get(selected.url)?.catch(() => {});
    if(selected.url===article.url) {
      if(action==='save') {saveLink(article.url);setLegacy(readShelf());setNotice('Saved on this Mac.');}
      return;
    }
    if (action === 'save' && selected.saved && !selected.dismissed && !selected.old) {
      setNotice('Reading state saved.');
      return;
    }
    if(selected.old) await importInOrder(originalLink(selected));
    await feed(['mark',selected.url,action,...(selected.included ? ['--title', earthrise.title] : [])]);
    if (action !== 'read') setNotice(action === 'dismiss' ? 'Dismissed · x cycles lists' : 'Reading state saved.');
  }
  async function markRead() {
    if (selected.url === article.url || selected.is_read || marking.current.has(selected.url)) return;
    const job = feedback('read');
    marking.current.set(selected.url, job);
    try {
      await job;
      if (!changing.current) await refresh();
    } catch {
      setNotice('Could not mark as read.');
    } finally {
      marking.current.delete(selected.url);
    }
  }
  async function subscribe(name) {
    const value=await feed(['follow',name,'--cadence',cadence]);
    wakeCollector(value.topic);
    setScreen('topics');setChosenTopic(value.topic);
    const wasFollowing = state.topics.some(t => t.enabled && t.name.toLowerCase() === value.topic.toLowerCase());
    setNotice('Following '+value.topic+(wasFollowing ? ' · '+cadence+' schedule saved' : ' · first brief requested'));
  }
  function beginEdit(mode,text='') {setDraft(text);setNotice('');setEditing(mode);}
  usePaneInput(active && !detail, (input,key,endBatch)=>{
    if(busy || !listReady)return;
    if (waitingForSave) {
      endBatch();
      if (input === 'r') void refresh();
      if (input === 'x') {
        setWaitingForSave(false);
        setFilter('Inbox');
        setChosen(earthrise.url);
      }
      return;
    }
    if(editing) {
      if(key.return) {
        if (key.eventType === 'repeat' || editInRead.current) return;
        endBatch();
        const action=editing;
        const session = editor.current;
        change(async()=>{
          let imported;
          if(action==='topic')await subscribe(draft.trim());
          else if(draft.trim()===article.url) {saveLink(article.url);setLegacy(readShelf());setNotice('Saved on this Mac.');}
          else {
            imported = await importInOrder(draft.trim());
          }
          return refreshed => {
            if (editor.current !== session) return;
            if (imported) {
              setWaitingForSave(!refreshed);
              setFilter('Saved');setChosen(imported.url);
              setNotice(imported.count === 1 && !all.has(imported.url) ? 'Just added · Saved' : imported.count+' saved · t for topics');
            }
            setEditing(false);setDraft('');
          };
        });
        return;
      }
      if (key.backspace || key.delete) setDraft(old => old.slice(0, -1));
      else if (key.ctrl && input === 'u') setDraft('');
      else if (input && !key.meta && !key.ctrl) setDraft(old => (old + input).slice(0, editing === 'topic' ? 120 : 340000));
      else return;
      // Preserve every character in this read, but confirmation needs the next one.
      if (!editInRead.current) {
        editInRead.current = true;
        queueMicrotask(() => { editInRead.current = false; });
      }
      return;
    }
    if(key.ctrl||key.meta)return;
    if (key.eventType === 'repeat' && !key.downArrow && !key.upArrow && input !== 'j' && input !== 'k') return;
    endBatch();
    if (input !== 'o') {
      openAttempt.current++;
      setOpenFeedback('');
    }
    if(input==='t') {setScreen(s=>s==='articles'?'topics':'articles');setNotice('');return;}
    const step=key.downArrow||input==='j'?1:key.upArrow||input==='k'?-1:0;
    if(screen==='topics') {
      if(step)setChosenTopic(names[Math.max(0,Math.min(names.length-1,names.indexOf(topic)+step))]);
      else if(input==='c')setCadence(intervals[(intervals.indexOf(cadence)+1)%intervals.length]);
      else if(input==='a')beginEdit('topic');
      else if(input==='e' && topic) {
        if (storedTopic) setNotice('Use a to add an interest. Suggested topics can be edited before following.');
        else beginEdit('topic',topic);
      }
      else if((key.return||input==='f')&&topic)change(()=>subscribe(topic));
      else if(input==='u'&&subscription)change(async()=>{await feed(['unfollow',topic]);setNotice('Schedule paused.');});
      return;
    }
    if(step&&entries.length) {
      const next = entries[Math.max(0, Math.min(entries.length - 1, articleIndex + step))];
      setChosen(bookmarkFor(next)?.href || next.url);
      setNotice('');
    }
    else if(input==='a')beginEdit('links');
    else if(input==='x') {const filters=['Inbox','Saved','Read','Dismissed'];setFilter(filters[(filters.indexOf(filter)+1)%filters.length]);setNotice('');}
    else if(input==='i' && filter!=='Inbox') {
      setFilter('Inbox');
      setChosen(firstArrival || chosen);
      setNotice('');
    }
    else if (input === 'f' && eligible && canRequest) {
      setNotice('');
      void retrieve();
    }
    else if (input === 'm' && reading?.bodyHash && filter !== 'Dismissed') void makeSummary();
    else if(input==='o' && selected) {
      const attempt = ++openAttempt.current;
      const report = message => {
        if (attempt === openAttempt.current) setOpenFeedback(message);
      };
      openOriginal(target).then(() => report('Opened original.'), () => report('Could not open original.'));
    }
    else if(key.return&&selected){
      const copy = selected.url === mutnovsky.url ? reload() : reading;
      setNotice('');
      setChosen(focused);
      setOpened({...selected, reading: copy});
      setDetail(true);
      void markRead();
    }
    else if(input==='s')change(()=>feedback('save'));
    else if(input==='d')change(()=>feedback(filter==='Dismissed'?'restore':'dismiss'));
  }, text=>{
    if (busy || waitingForSave || (!editing && screen !== 'articles')) return;
    if(editing==='topic')setDraft(old=>(old+text).slice(0,120));
    else {if(!editing)setEditing('links'); setDraft(old=>((editing?old:'')+text).slice(0,340000));}
  });
  if (detail && opened) {
    const update = opened.url === focused ? readerUpdate(opened) : '';
    return h(Reader, {key: opened.url, active, articleRow: opened,
      update: delivery && pending ? '' : update, delivery, width, height, top, left});
  }
  if(!active)return null;
  if(!listReady)return line('Loading reading list…','quiet');
  if(waitingForSave)return h(Box, {flexDirection:'column'},
    line('Saved. List unavailable.', 'quiet'),
    line('r retry · x inbox', 'label'));
  if (editing) {
    const available = Math.max(1, height - 3);
    const value = visibleText(draft);
    const limit = Math.max(1, width - 2);
    const rows = readingLines(value.slice(-limit * available), limit);
    const hidden = value.length > limit * available || rows.length > available;
    const shown = rows.slice(-available);
    return h(Box, {width, height, flexDirection:'column'},
      line(editing === 'topic' ? 'Follow a topic' : 'Save reading links', 'title'),
      line(editing === 'topic' ? 'Edit, then press Enter.' : 'Paste one URL per line.', 'quiet'),
      shown.map((part, index) => line((index ? '  ' : hidden ? '… ' : '› ') + part, 'selected', index)),
      line(busy ? 'Saving…' : notice, 'quiet'));
  }
  const msg = busy ? 'Saving…' : openFeedback || listError || (eligible && fetchNote) || notice || state.warning || legacy.warning;
  const hints = [];
  if (screen === 'articles') {
    hints.push(width < 28 ? 'a paste  x lists  t topics' : 'a paste · x views · t topics');
    if (selected) {
      const actions = [reading ? '↵ read' : '↵ view', filter === 'Dismissed' ? 'd restore' : 's save'];
      if (filter !== 'Dismissed' && selected.url !== article.url) actions.push('d dismiss');
      if (reading && width >= 52) actions.push('o original');
      hints.unshift(actions.join(width < 28 ? '  ' : ' · '));
    }
  }
  const count=Math.max(1,height-hints.length-(msg?1:0));
  const lines=[];let marker=0, preview, pinned=0;
  const add=(text,kind)=>lines.push(line(rowText(text,width),kind,lines.length));
  const pick=(text,selected)=>{if(selected)marker=lines.length;add((selected?'› ':'  ')+text,selected?'selected':undefined);};
  if(screen==='topics'){
    add('Followed interests','title');
    const action = subscription ? 'apply' : storedTopic ? 'resume' : 'follow';
    const shortcut = subscription ? 'u pause · ' : storedTopic ? '' : 'e edit · ';
    const schedule = width < 29 ? 'c ' + cadence : 'c cadence (' + cadence + ')';
    add('↵ ' + action + ' · ' + schedule, 'label');
    add(shortcut + 'a new · t back', 'quiet');
    pinned = Math.min(lines.length, Math.max(0, count - 1));
    for(const name of names){
      const own=state.topics.find(t=>t.name===name);
      pick(name+(own?' · '+(own.enabled?own.cadence:'paused'):state.suggested.includes(name)?' · from Saved':''),name===topic);
    }
    if(subscription)add('Next collection '+new Date(subscription.due*1000).toLocaleString(),'quiet');
  }else{
    const compact = count < 4 && Boolean(selected);
    add(compact && inboxRoute ? filter + ' · i Inbox' : 'Reading list · ' + filter, 'title');
    for (const [index, text] of receipts.entries()) {
      if (inboxRoute && index === 0) add('i Inbox · ' + text, 'label');
      else add(text, 'quiet');
    }
    pinned = Math.min(lines.length, Math.max(0, count - (compact ? 2 : 3)));
    if (filter === 'Inbox' && quietBrief && receipts.length <= 2 && !savedPreview) add('No saved articles.', 'quiet');
    if (!entries.length) {
      add(filter === 'Saved' ? 'No saved articles.' : 'No articles here yet.','quiet');
      add(width < 30 ? 'Paste a link to start.' : 'Paste a link to start reading.','quiet');
    }
    for (const item of entries) {
      const source = item.url === mutnovsky.url ? mutnovsky : readingFor(item.url);
      const title = source?.title || visibleText(item.title || linkTitle(item.url));
      const marks = [item.saved ? '★' : '', item.is_read ? '✓' : ''].filter(Boolean).join('');
      const place = bookmarkFor(item);
      const location = place ? (place.hash || place.search || 'Original') + ' · ' : '';
      const row = (marks ? marks + ' ' : '') + location + title;
      if (item !== selected) {
        pick(row, false);
        continue;
      }
      const [firstLine, nextLine, ...more] = readingLines(row, width - 2);
      const wrapTitle = nextLine && count - pinned >= 4;
      pick(firstLine + (nextLine && !wrapTitle ? '…' : ''), true);
      if (wrapTitle) add('  ' + nextLine + (more.length ? '…' : ''), 'selected');
      const included = width < 28 ? 'Readable' : 'Included · Readable';
      const availability = reading?.summaryOnly ? 'Summary' : reading === earthrise ? included : reading ? 'Contents saved' : 'Link only';
      const stage = item.is_read ? 'Read' : 'Unread';
      if (compact) {
        // Leave the title in place when feedback takes the third row.
        let status = reading?.summaryOnly ? 'Summary' : reading ? stage : 'Link only';
        if (item.url === article.url) status = 'Sample';
        if (eligible && canRequest) status = 'f via Exa';
        if (reading?.bodyHash && !reading.summary && filter !== 'Dismissed') {
          status = summaryState === 'pending' ? 'Summarizing' : 'm summary';
        }
        if (count > 1) add(status + ' · o original', 'label');
        marker = lines.length - 1;
        continue;
      }
      add(item.url === article.url ? 'Included sample · Readable' : availability+' · '+stage,'label');
      if (!reading) {
        const request = width < 28 ? 'o original · f via Exa' : 'o original · f text via Exa';
        add(eligible && canRequest ? request : 'o original', 'quiet');
      }
      if (reading?.bodyHash && !reading.summary) {
        if (summaryState === 'pending') add('Summary pending · Local', 'quiet');
        else if (filter === 'Dismissed') add('No summary', 'quiet');
        else add(summaryState === 'failed' ? 'No summary · m retry' : 'm make summary · Local', 'label');
      }
      if (reading?.summary) {
        const availability = reading.origin ? ' · ' + reading.origin : width < 52 ? ' · o original' : '';
        const status = width < 30 && !reading.origin ? 'Summary' : 'Summary available';
        add(reading.summaryOnly ? reading.publisher + ' · o original' : status + availability, 'quiet');
        const {summary, caption, imageHeight} = previewLayout(reading, {
          width, space: count - lines.length + articleIndex, following: entries.length - articleIndex - 1,
          png: previewPng, graphics,
        });
        for (const part of summary) add(part);
        if (imageHeight) {
          preview = {index: lines.length, height: imageHeight};
          for (let n = 0; n < imageHeight; n++) lines.push(null);
        }
        for (const credit of caption) add(credit, 'quiet');
      }
      marker=lines.length-1;
    }
  }
  const start=Math.max(0,marker-count+1);
  const viewport = [...lines.slice(0, pinned), ...lines.slice(pinned + start, start + count)];
  if (preview) {
    const row = preview.index - start;
    viewport.splice(row, preview.height, h(ArticleImage, {
      key: 'preview-' + reading.imageHash, png: previewPng, alt: reading.alt, width,
      height: preview.height, top: top + row, left,
    }));
  }
  return h(Box,{width,height,flexDirection:'column',overflow:'hidden'},viewport,
    msg || hints.length ? h(Box,{marginTop:'auto',flexDirection:'column'},
      msg ? line(msg,'quiet','notice') : null,
      hints.map(hint => line(hint,'label',hint))) : null);
}
