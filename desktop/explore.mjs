import {existsSync} from 'node:fs';
import React, {useEffect, useState} from 'react';
import {Box, Text, useInput, useIsScreenReaderEnabled, usePaste, useStdout} from 'ink';
import {article, earthrise, readingFor} from './article.mjs';
import {ArticleImage, supportsGraphics} from './graphics.mjs';
import {readLibrary, saveLink} from './library.mjs';
import {briefLines, useBriefDelivery} from './brief-delivery.mjs';
import {feed, wakeCollector, visibleText} from './job-client.mjs';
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
  const reading = readingFor(url);
  if (reading) return reading.title;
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

function Reader({url, savedAt, articleRow, width, height, top, left}) {
  const [scroll, setScroll] = useState(0);
  const {stdout} = useStdout();
  const screenReader = useIsScreenReaderEnabled();
  const [openNote, setOpenNote] = useState('');
  const reading = readingFor(url);
  const original = articleRow?.fragment ? url + '#' + articleRow.fragment : reading?.url || url;
  const lines = [];
  function add(text, kind, measure = width) {
    for (const part of wrapParagraph(text, measure)) lines.push({text: part, kind});
  }
  add(reading ? reading.title : visibleText(articleRow?.title || new URL(url).host), 'title');
  add(reading ? `${reading.publisher} · ${reading.publishedAt}` : new URL(url).host, 'quiet');
  const measure = Math.min(width, 64);
  let imageRow, imageHeight = 0;
  if (reading) {
    if (reading.summary) add('SIDEWORK SUMMARY', 'label');
    add(reading.summary || reading.excerpt, undefined, measure);
    if (reading.body) {
      add('NASA TEXT', 'label');
      add(reading.body[0], undefined, measure);
    }
    add('');
    imageRow = lines.length;
    const hasImage = existsSync(reading.imagePath);
    const graphics = supportsGraphics(stdout) && !screenReader;
    imageHeight = graphics && hasImage ? Math.min(8, Math.max(0, height - 2)) : 0;
    for (let i = 0; i < imageHeight; i++) lines.push({graphic: true});
    if (!imageHeight) add((hasImage ? '' : 'Still unavailable. ') + reading.alt, 'quiet', measure);
    add(reading.caption, undefined, measure);
    add(reading.credit, 'quiet', measure);
    if (reading.body) {
      add('');
      add('Original Caption', 'title');
      add(reading.body[1], undefined, measure);
    }
  } else {
    add('LINK ONLY', 'label');
    if (articleRow?.published) add('Published ' + visibleText(articleRow.published));
    if (savedAt) add('Added ' + localDate.format(new Date(savedAt)));
    if (articleRow?.topics?.length) add('Topics · ' + articleRow.topics.map(visibleText).join(', '));
    add('Open the publisher to read the article.');
  }
  add('');
  add(reading === article ? 'ORIGINAL  ·  bundled article' : 'ORIGINAL', 'label');
  add(original);
  const visible = Math.max(1, height - (openNote ? 1 : 0));
  const last = Math.max(0, lines.length - visible);
  const start = Math.min(scroll, last);
  useInput((input, key) => {
    if (key.ctrl || key.meta || key.eventType === 'release') return;
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    const delta = key.pageDown ? visible : key.pageUp ? -visible : step;
    if (delta) setScroll(value => Math.max(0, Math.min(last, Math.min(value, last) + delta)));
    if (key.home) setScroll(0);
    if (key.end) setScroll(last);
    if (input === 'o') {
      openOriginal(original).then(() => setOpenNote('Opened original.'), () => setOpenNote('Could not open original. Use the link above.'));
    }
  });
  const screen = [];
  const imageStart = Math.max(start, imageRow ?? 0);
  const imageEnd = Math.min(start + visible, (imageRow ?? 0) + imageHeight);
  for (let i = start; i < Math.min(lines.length, start + visible); i++) {
    if (lines[i].graphic && i === imageStart) {
      screen.push(h(ArticleImage, {key: 'still', imagePath: reading.imagePath, alt: reading.alt, width, height: imageEnd - imageStart, top: top + i - start, left}));
      i = imageEnd - 1;
    } else {
      screen.push(line(lines[i].text, lines[i].kind, i));
    }
  }
  if (openNote) screen.push(h(Box, {key: 'status', marginTop: 'auto'}, line(openNote, 'quiet')));
  return h(Box, {width, height, flexDirection: 'column', overflow: 'hidden'}, screen);
}

const empty = {articles:[], topics:[], briefs:[], suggested:[], catalog:[]};
const intervals = ['daily','weekly','hourly'];

export function exploreHelp({width, detail, editing}) {
  if (editing) return 'Enter confirm · Esc cancel';
  if (detail) return width < 36 ? '↑↓ scroll · o original · Esc' : '↑↓ scroll · o original · Esc back';
  return width < 55 ? 'Tab switch · q quit' : '';
}

export function Explore({active, detail, setDetail, editing, setEditing, width, height, top=1, left=1}) {
  const [state,setState] = useState(empty);
  const [legacy,setLegacy] = useState({links:[],warning:''});
  const [screen,setScreen] = useState('articles');
  const [chosen,setChosen] = useState('');
  const [chosenTopic,setChosenTopic] = useState('');
  const [cadence,setCadence] = useState('daily');
  const [filter,setFilter] = useState('Inbox');
  const [draft,setDraft] = useState('');
  const [notice,setNotice] = useState('');
  const [busy,setBusy] = useState(false);
  const refresh = () => feed(['list']).then(setState);
  useEffect(() => {
    if (!active) return;
    let alive=true, pending=false;
    setLegacy(readShelf());
    async function update() {
      if (pending) return;
      pending=true;
      try { const data=await feed(['list']); if(alive)setState(data); }
      catch (e) { if(alive)setNotice(e.message); }
      finally { pending=false; }
    }
    update();
    const timer=setInterval(update,3500);
    return () => {alive=false; clearInterval(timer);};
  },[active]);
  async function change(fn) {
    if(busy)return;
    setBusy(true);
    try { await fn(); await refresh(); } catch(e) { setNotice(e.message); }
    finally { setBusy(false); }
  }
  const legacyRows=legacy.links.map(i=>{
    const url=new URL(i.url);
    const fragment = i.url === article.url ? '' : url.hash.slice(1);
    if(i.url!==article.url)url.hash='';
    return {url:url.href,title:linkTitle(i.url),saved:1,first_seen:Date.parse(i.savedAt)/1000,old:true,fragment};
  });
  const featured = [...state.articles, ...legacyRows].find(row => readingFor(row.url) === earthrise)
    || {url:earthrise.url, title:earthrise.title, included:true};
  const all=new Map([[featured.url, featured], ...legacyRows.map(a=>[a.url,a])]);
  if (!all.has(article.url)) all.set(article.url,{url:article.url,title:article.title,sample:true});
  for (const row of state.articles) {
    const fragment = row.fragment || all.get(row.url)?.fragment;
    all.set(row.url,{...row,fragment});
  }
  const entries=[...all.values()].filter(a=>filter==='Dismissed'?a.dismissed:
    !a.dismissed && (filter==='Inbox'||(filter==='Saved'?a.saved:a.is_read)));
  const latest = state.briefs[0];
  const loading = state === empty && !notice;
  const delivery = useBriefDelivery({briefs: state === empty ? null : state.briefs, active, detail});
  const quietBrief = latest?.status === 'ready' && (latest.new_count ?? latest.count) === 0;
  const savedPreview = filter === 'Inbox' && quietBrief
    ? entries.find(item => item.saved && readingFor(item.url)) || entries.find(item => item.saved)
    : null;
  const selected=entries.find(a=>a.url===chosen) || savedPreview || entries[0];
  const articleIndex=entries.indexOf(selected);
  const savedNames = new Set(state.topics.map(t => t.name.toLowerCase()));
  const suggestions = [...new Set([...state.suggested, ...state.catalog])]
    .filter(name => !savedNames.has(name.toLowerCase()));
  const names = [...state.topics.map(t => t.name), ...suggestions];
  const topic=names.find(n=>n===chosenTopic) || names[0];
  const storedTopic = state.topics.find(t => t.name === topic);
  const subscription = storedTopic?.enabled ? storedTopic : null;
  async function feedback(action) {
    if(!selected)return;
    if(selected.url===article.url) {
      if(action==='save') {saveLink(article.url);setLegacy(readShelf());setNotice('Saved on this Mac.');}
      return;
    }
    if(selected.old) await feed(['import'],selected.fragment ? selected.url+'#'+selected.fragment : selected.url);
    await feed(['mark',selected.url,action,...(selected.included ? ['--title', earthrise.title] : [])]);
    setNotice(action==='dismiss'?'Dismissed. Press x to see dismissed stories.':'Reading state saved.');
  }
  async function subscribe(name) {
    const value=await feed(['follow',name,'--cadence',cadence]);
    wakeCollector(value.topic);
    setScreen('topics');setChosenTopic(value.topic);
    const wasFollowing = state.topics.some(t => t.enabled && t.name.toLowerCase() === value.topic.toLowerCase());
    setNotice('Following '+value.topic+(wasFollowing ? ' · '+cadence+' schedule saved' : ' · first brief requested'));
  }
  function beginEdit(mode,text='') {setDraft(text);setNotice('');setEditing(mode);}
  usePaste(text=>{
    if(editing==='topic')setDraft(old=>(old+text).slice(0,120));
    else {if(!editing)setEditing('links'); setDraft(old=>((editing?old:'')+text).slice(0,340000));}
  },{isActive:active&&!detail});
  useInput((input,key)=>{
    if(key.eventType==='release'||key.escape||key.tab||busy||loading)return;
    if(editing) {
      if(key.return) {
        const action=editing;
        change(async()=>{
          if(action==='topic')await subscribe(draft.trim());
          else if(draft.trim()===article.url) {saveLink(article.url);setLegacy(readShelf());setNotice('Saved on this Mac.');}
          else {
            const r=await feed(['import'],draft.trim());
            setFilter('Saved');setChosen(r.url);setNotice(r.count+' saved · t to explore suggested topics');
          }
          setEditing(false);setDraft('');
        });
      } else if(key.backspace||key.delete) setDraft(old=>old.slice(0,-1));
      else if(key.ctrl&&input==='u')setDraft('');
      else if(input&&!key.meta&&!key.ctrl)setDraft(old=>(old+input).slice(0,editing==='topic'?120:340000));
      return;
    }
    if(key.ctrl||key.meta)return;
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
    if(step&&entries.length)setChosen(entries[Math.max(0,Math.min(entries.length-1,articleIndex+step))].url);
    else if(input==='a')beginEdit('links');
    else if(input==='x') {const filters=['Inbox','Saved','Read','Dismissed'];setFilter(filters[(filters.indexOf(filter)+1)%filters.length]);}
    else if(key.return&&selected){setChosen(selected.url);setDetail(true);if(selected.url!==article.url)change(()=>feedback('read'));}
    else if(input==='s')change(()=>feedback('save'));
    else if(input==='d')change(()=>feedback(filter==='Dismissed'?'restore':'dismiss'));
  },{isActive:active&&!detail});
  if(!active)return null;
  if (loading) return line('Loading reading list…', 'quiet');
  if (detail && selected) return h(Box, {width, height, flexDirection: 'column'},
    h(Reader, {key: selected.url, url: selected.url, articleRow: selected,
      savedAt: selected.first_seen ? selected.first_seen * 1000 : null,
      width, height: height - 1, top, left}),
    line(delivery, 'quiet'));
  if(editing)return h(Box,{width,height,flexDirection:'column'},
    line(editing==='topic'?'Follow a topic':'Save reading links','title'),
    line(editing==='topic'?'Edit the topic, then press Enter.':'One URL per line. Optionally add a tab and title.','quiet'),
    line('› '+visibleText(draft).slice(-Math.max(6,width-4)),'selected'),
    line(notice || (busy?'Saving…':''),'quiet'));
  const lines=[];let marker=0;
  const add=(text,kind)=>lines.push(line(rowText(text,width),kind,lines.length));
  const pick=(text,selected)=>{if(selected)marker=lines.length;add((selected?'› ':'  ')+text,selected?'selected':undefined);};
  if(screen==='topics'){
    add('Followed interests','title');
    const action = subscription ? 'apply cadence' : storedTopic ? 'resume' : 'follow';
    add('↵ '+action+' · c cadence ('+cadence+')'+(storedTopic ? '' : ' · e edit suggestion')+
      ' · a new'+(subscription ? ' · u pause' : '')+' · t back','quiet');
    for(const name of names){
      const own=state.topics.find(t=>t.name===name);
      pick(name+(own?' · '+(own.enabled?own.cadence:'paused'):state.suggested.includes(name)?' · from Saved':''),name===topic);
    }
    if(subscription)add('Next collection '+new Date(subscription.due*1000).toLocaleString(),'quiet');
  }else{
    add('Reading list · '+filter,'title');
    const receipts = briefLines(state.briefs);
    for (const text of receipts) add(text, 'quiet');
    if (!entries.length) {
      add(filter === 'Saved' ? 'No saved articles.' : 'No articles here yet.','quiet');
      add('Paste a link to start reading.','quiet');
    }
    for (const item of entries) {
      const reading = readingFor(item.url);
      const title = reading?.title || visibleText(item.title || linkTitle(item.url));
      const marks = [item.saved ? '★' : '', item.is_read ? '✓' : ''].filter(Boolean).join('');
      const row = (marks ? marks+' ' : '')+title;
      if (item !== selected) {
        pick(row, false);
        continue;
      }
      const [firstLine, nextLine, ...more] = wrapParagraph(row, width - 2);
      pick(firstLine, true);
      if (nextLine) add('  ' + nextLine + (more.length ? '…' : ''), 'selected');
      const availability = reading ? 'Ready to read' : 'Link only';
      const stage = item.is_read ? 'Read' : 'Unread';
      add(item.url === article.url ? 'Included sample · Readable' : availability+' · '+stage,'label');
      if (reading?.summary && (height >= 17 || receipts.length <= 2)) {
        add('Summary available','quiet');
        const [first, second, ...rest] = wrapParagraph(visibleText(reading.summary), Math.min(width,64));
        add(first,'quiet');
        if (second) add(rest.length ? rowText(second+'…',Math.min(width,64)) : second,'quiet');
      }
      marker=lines.length-1;
    }
  }
  const msg=notice || legacy.warning;
  const hints = [];
  if (screen === 'articles') {
    hints.push('a paste · x views · t topics');
    if (selected) {
      const actions = (readingFor(selected.url) ? '↵ read' : '↵ view') + (filter==='Dismissed' ? ' · d restore' : ' · s save');
      hints.unshift(actions + (filter!=='Dismissed' && selected.url!==article.url ? ' · d dismiss' : ''));
    }
  }
  const count=Math.max(1,height-hints.length-(msg?1:0));
  const start=Math.max(0,marker-count+1);
  return h(Box,{width,height,flexDirection:'column',overflow:'hidden'},lines.slice(start,start+count),
    msg || hints.length ? h(Box,{marginTop:'auto',flexDirection:'column'},
      msg ? line(msg,'quiet','notice') : null,
      hints.map(hint => line(hint,'label',hint))) : null);
}
