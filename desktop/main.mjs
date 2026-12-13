import React, {useCallback, useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, render, useApp, useInput, useWindowSize} from 'ink';
import {Projects, projectsHelp} from './projects.mjs';
import {Explore, exploreHelp} from './explore.mjs';

import {Handoffs} from './handoffs.mjs';
import {holdForRead} from './input-batch.mjs';

const h = React.createElement;
const accent = '#89c7b6';

function SideWork() {
  const {exit} = useApp();
  const {columns, rows} = useWindowSize();
  const [handoffs, setHandoffs] = useState(false);
  const [tab, setTab] = useState('Projects');
  const [projectDetail, setProjectDetail] = useState(false);
  const [projectPanel, setProjectPanel] = useState(null);
  const [hint, setCheckHint] = useState(null);
  const [articleDetail, setArticleDetail] = useState(false);
  const [editing, setEditing] = useState(false);
  const [projectEditing, setProjectEditing] = useState(false);
  const [badge, setBadge] = useState(false);
  const inProjects = tab === 'Projects';
  const switching = useRef(false);
  const canHandleInput = useCallback(() => !switching.current, []);
  // A single terminal read can deliver several keys before React changes the active view.
  const deferInput = useCallback(() => holdForRead(switching), []);
  const changeEditor = useCallback(value => {
    if (value) deferInput();
    setProjectEditing(value);
  }, [deferInput]);
  useLayoutEffect(() => { switching.current = false; }, [tab, handoffs]);
  function switchTab() {
    switching.current = true;
    setTab(inProjects ? 'Explore' : 'Projects');
  }
  const delegated = ['compare', 'experiment', 'search-review', 'search-checks', 'setup'].includes(projectPanel);
  function closeView() {
    deferInput();
    setProjectEditing(false);
    setCheckHint(null);
    setProjectPanel(null);
    setProjectDetail(false);
    setBadge(false);
  }
  const projectInput = ['add-app','manual-chat'].includes(projectPanel);
  const width = Math.max(1, columns - 4);
  const height = Math.max(1, rows - 4);
  const small = columns < 30 || rows < 9;
  const textEntry = editing || projectInput || projectEditing;

  useInput((input, key) => {
    if (key.eventType === 'release' || handoffs || switching.current) return;
    if (inProjects && delegated && !small) {
      if (projectPanel !== 'setup' && !projectEditing) {
        if (key.tab) switchTab();
        if (input === 'q' && !key.meta && !key.ctrl) exit();
      }
      return;
    }
    if (inProjects && projectInput) {
      if (key.escape) {
        deferInput();
        setProjectPanel(null);
      }
      return;
    }
    if (inProjects && !projectDetail && !key.ctrl && !key.meta && input === 'h' && !small) { switching.current = true; setHandoffs(true); return; }
    if (small) {
      if (!textEntry && input === 'q' && !key.ctrl && !key.meta) exit();
      return;
    }
    if (key.escape) {
      deferInput();
      if (editing) setEditing(false);
      else if (inProjects && projectPanel) {
        if (projectPanel === 'list-history') setProjectDetail(false);
        setProjectPanel(null);
      }
      else if (inProjects) setProjectDetail(false);
      else setArticleDetail(false);
      return;
    }
    if (editing) return;
    if (key.tab) switchTab();
    if (input === 'q' && !key.meta && !key.ctrl) exit();
  });

  const checkHint = hint?.width === width && hint.height === height ? hint.text : '';
  const help = handoffs ? 'Esc back' : inProjects
    ? (projectDetail ? '' : 'h handoffs · ') + projectsHelp({width, detail: projectDetail, panel: projectPanel, checkHint})
    : exploreHelp({width, detail: articleDetail, editing});
  const rule = () => h(Text, {dimColor: true, wrap: 'truncate-end'}, '─'.repeat(width));
  const compact = width < 32;
  const tabs = ['Projects', 'Explore'];
  const labelFor = name => name === 'Projects' && badge ? 'Projects•' : name;
  // Reserve the full tab names and their gaps before fitting a complete shortcut hint.
  const labels = ['SideWork', ...tabs.map(labelFor)].join(compact ? ' ' : '  ');
  const room = width - labels.length - 1;
  const tabHint = ['Tab switch  ·  q quit', 'Tab ⇄  q', 'Tab', '⇥'].find(hint => hint.length <= room);
  const tabLabel = name => {
    const label = labelFor(name);
    return h(Text, {
      key: name,
      bold: tab === name,
      color: tab === name ? 'black' : undefined,
      backgroundColor: tab === name ? accent : undefined,
    }, compact ? label : ' ' + label + ' ');
  };

  return h(Box, {width: columns, height: rows, flexDirection: 'column', paddingX: small ? 0 : 2},
    small ? h(Text, null, textEntry || handoffs ? 'Enlarge pane to 30×9' : 'Enlarge pane to 30×9 · q quit') : h(Box, {height: 1, columnGap: compact ? 1 : 0},
      h(Text, {bold: true}, compact ? 'SideWork' : 'SideWork '),
      tabs.map(tabLabel),
      tabHint && h(Box, {marginLeft: 'auto'}, h(Text, {dimColor: true},
        handoffs || editing || projectInput || (inProjects && (projectEditing || projectPanel === 'setup')) ? '' : tabHint))),
    !small && rule(),
    h(Box, {height, width, flexDirection: 'column', overflow: 'hidden'},
      handoffs && h(Handoffs, {active:!small, close: () => setHandoffs(false), width, height, canHandleInput, deferInput}),
      h(Projects, {active: !handoffs && !small && inProjects, width, height, detail: projectDetail, setDetail: setProjectDetail, panel: projectPanel, setPanel: setProjectPanel,
        delegated, canHandleInput, deferInput, onCheckHint:setCheckHint, onClose:closeView, onEditingChange:changeEditor, onBadge:setBadge, onSwitch:switchTab}),
      h(Explore, {active: !small && !inProjects, width, height, top: 3, left: 3, detail: articleDetail, setDetail: setArticleDetail, editing, setEditing})),
    !small && rule(),
    !small && h(Text, {wrap: 'truncate-end'}, help));
}

if (!process.stdin.isTTY || !process.stdout.isTTY) {
  process.stderr.write('SideWork needs an interactive terminal. Run npm start in a terminal pane.\n');
  process.exitCode = 1;
} else {
  await render(h(SideWork), {alternateScreen: true, interactive: true}).waitUntilExit();
}
