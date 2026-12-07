import React, {useState} from 'react';
import {Box, Text, useInput} from 'ink';
import {openOriginal} from './open-original.mjs';
import {readProjectRecord} from './project-record.mjs';
import {wrapParagraph, rowText} from './text.mjs';

const h = React.createElement;
const accent = '#89c7b6';
const styles = {
  title: {bold: true},
  label: {color: accent, bold: true},
  muted: {dimColor: true},
  passage: {italic: true},
  selected: {color: 'black', backgroundColor: accent, bold: true},
};

const examples = [
  {name: 'Incomplete', summary: '1 of 2 sources checked', detail: 'The Django 6.0 release notes timed out. The refresh ended with one usable source.', hasEarlier: true},
  {name: 'Failed', summary: 'Expected a text result', detail: 'The comparison script exited successfully but returned only whitespace. This run produced no decision.', hasEarlier: true},
  {name: 'Checking', summary: 'Source refresh in progress', detail: 'The collector has read Django 5.2.8 and is waiting for the Django 6.0 release notes. The comparison is still open.'},
  {name: 'Empty', summary: 'No results yet', detail: 'This example project has its task and handoff. Its first comparison has yet to run.'},
];

function loadRecord() {
  try {
    return {record: readProjectRecord()};
  } catch (error) {
    return {error: error.message};
  }
}

function sourceLines(record) {
  const release = record.added;
  return [
    ['RECORDED SOURCE', 'label'],
    [`Django ${release.django} release notes`, 'title'],
    [`Python compatibility · snapshot ${record.observed}`, 'muted'],
    [''],
    [`“${release.passage}”`, 'passage'],
    [release.source],
    [''],
    [`Before   Python ${record.before.python} → Django ${record.before.django}`],
    [`After    Python ${record.after.python} → Django ${record.after.django}`],
    ['Dropping Python 3.11 made Django 6.0 eligible on the same saved sources.'],
    [''],
    [`Also checked · Django ${record.previous.django}`, 'title'],
    [`“${record.previous.passage}”`, 'passage'],
    [record.previous.source],
    [''],
    ['Recorded Archil stdout', 'title'],
    [record.returned],
    ['Staged inputs   compare.py and observations.json'],
    ['Snapshot SHA-256', 'muted'],
    [record.digest],
    ['Trace   spikes/archil/live-composition.json'],
    ['The verifier reopened the inputs. The decisions were returned on stdout.'],
  ];
}

function exampleLines(example, record) {
  const lines = [
    ['DESIGNED EXAMPLE', 'label'],
    [`${example.name} — ${example.summary}`, 'title'],
  ];
  if (example.name !== 'Empty') {
    const python = example.name === 'Failed' ? '3.15' : '3.12';
    lines.push([`Example run · 2026-12-07 · Python ${python}`, 'muted']);
  }
  lines.push([''], [example.detail]);
  if (example.name === 'Incomplete') {
    lines.push([''], ['Checked · Django 5.2.8', 'title'], [`“${record.previous.passage}”`, 'passage'], [record.previous.source], ['Missing · Django 6.0 release notes', 'muted']);
  }
  if (example.hasEarlier) {
    lines.push([''], ['Last complete comparison', 'title'], [`${record.observed} · Python ${record.after.python} · recorded stdout`], ['Press p to inspect the earlier result.']);
  }
  return lines;
}

export function projectsHelp({width, detail}) {
  if (detail) return width < 52 ? '↑↓ scroll  Esc back' : '↑↓ scroll   Esc back';
  return width < 52 ? '↑↓ select  ↵ inspect' : '↑↓ select   Enter inspect';
}

export function Projects({width, height, active, detail, setDetail}) {
  const [{record, error}] = useState(loadRecord);
  const [selection, setSelection] = useState(0);
  const [offset, setOffset] = useState(0);
  const [previous, setPrevious] = useState(false);
  const [notice, setNotice] = useState('');
  const columns = Math.max(1, width);
  const rows = Math.max(1, height);
  const example = examples[selection - 1];
  const inSource = !example || previous;
  const content = [];
  const add = (text, style) => {
    for (const line of wrapParagraph(text, columns)) content.push({text: line, style});
  };
  let selectedLine = 0;
  let sourceURL;
  if (error) {
    add('Project recording unavailable', 'title');
    add(error);
    add('Restore the two bundled fixtures and reopen SideWork.');
  } else if (detail) {
    const paragraphs = inSource ? sourceLines(record) : exampleLines(example, record);
    sourceURL = inSource ? record.added.source : example.name === 'Incomplete' ? record.previous.source : undefined;
    for (const [text, style] of paragraphs) add(text, style);
  } else {
    const compact = rows < 17 || columns < 49;
    add('Django compatibility', 'title');
    add('Imported project example · spikes/project-example/', 'muted');
    add(compact ? 'Task     Check Django 6 eligibility.' : 'Task      Can the team move to Django 6?');
    add(compact ? 'Handoff  Reuse the Dec 6 sources.' : 'Handoff   Reuse the December 6 sources after dropping Python 3.11.');
    if (!compact) add('');
    add('RECORDED RESULT  ·  Archil stdout', 'label');
    const titles = [`Django ${record.added.django} now qualifies`, ...examples.map(item => `${item.name} — ${item.summary}`)];
    for (const [i, title] of titles.entries()) {
      if (i === 1) add('STATE EXAMPLES', 'label');
      if (selection === i) selectedLine = content.length;
      const text = rowText(`${selection === i ? '›' : ' '} ${title}`, columns);
      content.push({text: text.padEnd(columns), style: selection === i ? 'selected' : undefined});
    }
    add('─'.repeat(Math.min(columns, 76)), 'muted');
    if (example) {
      add(`${example.name} · designed example`, 'title');
      add(example.detail);
    } else {
      add(`Before   Python ${record.before.python} → Django ${record.before.django}`);
      add(`After    Python ${record.after.python} → Django ${record.after.django}`);
      add(`Same source snapshot · ${record.observed}`, 'muted');
    }
  }

  const detailHint = sourceURL && detail ? 'o open original' : '';
  const status = detail ? (notice || detailHint) : '';
  const visibleCount = Math.max(1, rows - (status ? 1 : 0));
  const lastOffset = Math.max(0, content.length - visibleCount);
  const start = detail ? Math.min(offset, lastOffset) : Math.max(0, selectedLine - visibleCount + 1);

  useInput((input, key) => {
    if (!record || key.ctrl || key.meta || key.tab || key.eventType === 'release') return;
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    if (detail) {
      if (step) setOffset(value => Math.max(0, Math.min(lastOffset, Math.min(value, lastOffset) + step)));
      if (input === 'p' && example?.hasEarlier && !previous) {
        setPrevious(true);
        setNotice('');
        setOffset(0);
      }
      if (input === 'o' && sourceURL) {
        openOriginal(sourceURL).then(() => setNotice('Opened original in browser.'), () => setNotice('Could not open browser. Use the source URL above.'));
      }
      return;
    }
    if (step) setSelection(value => Math.max(0, Math.min(examples.length, value + step)));
    if (key.return) {
      setPrevious(false);
      setOffset(0);
      setNotice('');
      setDetail(true);
    }
  }, {isActive: active});

  if (!active) return null;
  return h(Box, {width: columns, height: rows, flexDirection: 'column', overflow: 'hidden'},
    content.slice(start, start + visibleCount).map(({text, style}, i) =>
      h(Text, {key: i, ...styles[style], wrap: 'truncate-end'}, text || ' ')),
    status ? h(Box, {marginTop: 'auto'}, h(Text, {dimColor: true, wrap: 'truncate-end'}, status)) : null,
  );
}
