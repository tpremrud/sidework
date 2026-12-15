import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {Box, Text, useApp, useInput, usePaste} from 'ink';
import {archilCli, displayName, regions, SetupError} from './archil-cli.mjs';
import {checkRunners, keySource, privateDisks, runnerSettings, runtimeOverrides, summarizeRunners} from './archil-runners.mjs';
import {lastDisk, rememberDisk} from './archil-selection.mjs';
import {rowText, wrapParagraph} from './text.mjs';
import {statSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

export const setupEntry = {
  id: 'archil-setup', kind: 'setup', headline: 'Connect to Archil', action: 'Choose a connection',
};

function runtimeInstalled(env) {
  const modules = env.SIDEWORK_ARCHIL_MODULES || env.SNAKE_ARCHIL_MODULES ||
    fileURLToPath(new URL('../apps/node_modules', import.meta.url));
  try {
    return ['index.mjs', 'tunnel.mjs'].every(name => statSync(join(modules, 'disk/dist', name)).isFile());
  } catch {
    return false;
  }
}

// Return only display-safe states. No key file reads, SDK execution, login, or requests.
export function localSetup(env = process.env) {
  const key = keySource(env);
  const runtime = runtimeInstalled(env);
  const region = Boolean(env.ARCHIL_REGION?.trim());
  const disk = Boolean(env.ARCHIL_DISK_ID?.trim());
  const override = !runtime && Boolean(env.SIDEWORK_ARCHIL_MODULES || env.SNAKE_ARCHIL_MODULES);
  return {runtime, key, region, disk, override,
    complete: runtime && region && disk && ['Environment', 'Private file'].includes(key)};
}

export function setupDetail(add, setup) {
  add('Connect to Archil', 'title');
  add('Local · Account unchecked');
  add('');
  const setting = (label, status) => add(label.padEnd(16) + status);
  setting('App runtime', setup.runtime ? 'Found' : 'Missing');
  setting('Key source', setup.key);
  setting('Region', setup.region ? 'Set' : 'Missing');
  setting('Disk ID', setup.disk ? 'Set' : 'Missing');
  add('');
  if (setup.complete) {
    add('Local settings found', 'label');
    add('Press Esc, then a to add an app. Opening it uses credits.');
  } else {
    add('Next step', 'label');
    if (setup.key === 'Empty env') {
      add('Unset ARCHIL_API_KEY in your shell and restart. It overrides the key file.');
    } else if (['Not private', 'Check file', 'Empty'].includes(setup.key)) {
      add('Use a private, nonempty key file as shown in the README.');
    } else if (setup.override) {
      add('Clear the app runtime override and restart using the README launch command.');
    } else if (!setup.runtime) {
      add('From the repository root run');
      add('npm ci --prefix apps');
    } else {
      add('Follow the account steps in the README, then restart from that shell.');
    }
  }
  add('');
  add('README → Play and resume Snake');
  add('');
  add('This checks local file metadata and settings only. The app uses a regional key, a Disk ID and a matching region. Never paste credentials into Projects.');
  add('To change environment settings, restart SideWork from the configured shell.');
}

const h = React.createElement;
const accent = '#89c7b6';
const methods = ['Use existing profile', 'Sign in with browser', 'Use private key', 'Stay local'];
const home = () => ({step:'home', index:0, last:lastDisk()});
const diskTag = disk => '…' + disk.id.split('-')[1].slice(-8);

function chooseDisk(disks, identity) {
  const last = lastDisk();
  const index = Math.max(0, disks.findIndex(d => d.id === last?.id && d.region === last.region));
  return {step:'disks', index, disks, ...identity};
}

function runnerSteps(runner, disk) {
  const app = runner === 'app';
  const {disk:variable} = runnerSettings[runner];
  const unset = runtimeOverrides(runner, process.env).map(key => 'Unset ' + key);
  return [
    ...(!app ? [
      'Ordinary jobs · archil==0.26.0',
      'Run experiment (live) needs a separate Python 3.11+ env with archil==0.26.1.',
    ] : []),
    ...unset,
    ...(process.env.ARCHIL_API_KEY ? ['Unset ARCHIL_API_KEY for files'] : []),
    disk ? 'ARCHIL_REGION=' + disk.region : 'Set ARCHIL_REGION.',
    'Set ' + variable, disk?.id || 'Use the full Disk ID.',
    ...(app ? [
      'Point SIDEWORK_ARCHIL_KEY_FILE', 'at a private regional key.', 'npm ci --prefix apps',
      'Restart from that shell.',
      ...(unset.length ? [] : ['Old projects keep their Disk.']),
    ] : [
      'Use a private regional key at', '~/.config/sidework/', 'archil-api-key',
      'Set SIDEWORK_PYTHON. Restart.',
    ]),
  ];
}

function screen(page, width) {
  const {step, profile, disk, account} = page;
  const options = '↑↓ Choose · Enter Select';
  const back = 'Esc Back';
  const steps = '1 App steps · 2 Job steps';
  switch (step) {
    case 'home':
      return {title:'Connect to Archil', lines:['Local · Account unchecked',
        ...(page.last ? ['Last Disk ' + diskTag(page.last), page.last.region + ' · Unchecked'] : []), ''],
        choices:methods, after:['', 'No app or job will start.'], footer:[options, 'Esc Projects']};
    case 'consent':
      return {title:'Sign in with browser', lines:[
        'Approval creates a regional API key for your account or organization.',
        '', 'This Mac gets a new profile. It becomes the CLI default.',
        ...(process.env.ARCHIL_REGION ? ['Choose ' + process.env.ARCHIL_REGION + '.'] : []),
        'Return here to choose a Disk.',
        ...(page.ignoredPaste ? ['Paste ignored. Type b.'] : []),
      ], footer:['b Open browser · Esc Cancel']};
    case 'pending':
      return {title:page.title, lines:page.browser && !page.approved ? [
        'Approve in the browser on this Mac, then return here.', '',
        'Cancelling stops the wait. An approved key may still exist.',
      ] : ['Reading settings or Disk metadata only.', 'No compute started.'], footer:['Esc Cancel']};
    case 'error':
      return {title:'Connection paused', lines:[page.message, '',
        ...(page.browser ? ['If you approved, check the default profile and console API keys before trying again.'] : []),
        'Last Disk unchanged.'], footer:['Enter Choose another way', 'Esc Projects']};
    case 'profiles': {
      const selected = page.profiles[page.index];
      const region = regions.includes(selected.region) && !selected.custom ? selected.region : 'Unsupported';
      return {title:'Choose profile', lines:['Using it keeps your default.', ''],
        choices:page.profiles.map(p => displayName(p.name, 'Private profile')),
        after:['', (selected.current ? 'Default' : 'Saved') + ' · ' + region,
          'Enter checks the profile and lists its Disks.'], footer:[options, back]};
    }
    case 'disks': {
      const current = page.disks[page.index];
      const lines = profile ? [
        rowText('CLI account · ' + account, width), 'Region · ' + profile.region, 'Profile key accepted',
      ] : [
        'App key · ' + keySource(process.env), 'Job key · ' + keySource(process.env, 'job'),
        ...(process.env.ARCHIL_API_KEY ? ['Env key overrides files.'] : []),
        'Region · ' + (current?.region || 'Set ARCHIL_REGION'),
      ];
      const choices = page.disks.map(d => {
        const label = d.name || (d.id === process.env.ARCHIL_DISK_ID ?
          d.id === process.env.SIDEWORK_ARCHIL_DISK_ID ? 'App + job' : 'App' : 'Job');
        const tag = diskTag(d);
        return rowText(label, width - tag.length - 3) + ' ' + tag;
      });
      const unavailable = current?.available === false;
      const canChoose = page.disks.some(d => d.available !== false);
      const hint = unavailable ? '↑↓ Choose another Disk' : '↑↓ Choose · Enter Review';
      return {title:profile ? 'Choose Disk' : 'Use private key', lines:[...lines, ''], choices,
        after:current ? [!canChoose ? 'No available Disks' : unavailable ? 'Disk unavailable' : ''] :
          ['Set the region and a Disk ID in your shell. Restart here.'],
        footer:[...(canChoose ? [hint] : []), ...(!profile ? [steps] : []), back]};
    }
    case 'review':
      return {title:'Verify access', lines:[
        rowText(disk.name || 'Configured Disk', width), disk.id, disk.region,
        'Read Disk metadata with ' + (profile ? 'the CLI and this shell’s keys.' : 'matching keys in this shell.'),
        'Save this choice locally.', 'Old projects keep their Disk.', 'No compute starts.',
        ...(page.ignoredPaste ? ['Paste ignored. Type v.'] : []),
      ], footer:['v Verify access', back]};
    case 'result': {
      const {app, job} = page.runners;
      const jobVisible = job === 'Visible';
      const {checked, visible} = page.summary;
      return {title:profile || visible ? 'Disk visible' : 'Disk not verified', lines:[
        ...(profile ? [rowText('CLI account · ' + account, width)] : ['Private key · No CLI login']),
        rowText(disk.name || 'Disk', width - 10) + ' ' + diskTag(disk), 'Disk region · ' + disk.region,
        ...(!page.unsaved ? [''] : []), 'This shell',
        (checked < 2 ? 'Incomplete · ' : '') + checked + ' of 2 checked',
        'App  ' + app, 'Job  ' + job + (jobVisible ? ' · Disk only' : ''),
        ...(visible < 2 ? ['Runner setup required'] : []),
        ...(profile && visible < 2 ? ['CLI keys stay with the CLI.'] : []),
        jobVisible ? 'Experiments & compute untested' : 'Compute untested.',
        ...(page.unsaved ? [page.unsaved] : []),
      ], footer:[steps, 'c Change · Esc Projects']};
    }
    case 'steps': {
      const source = page.previous;
      const selected = source.disk || source.disks?.[source.index];
      const app = page.runner === 'app';
      return {title:app ? 'App setup' : 'Job setup · one env per shell',
        lines:runnerSteps(page.runner, selected), footer:app ? [steps, back] : ['1 App steps · Esc Back']};
    }
  }
}

export function ArchilSetup({width, height, onClose, onSwitch, active = true, canHandleInput = () => true}) {
  const [page, setPage] = useState(home);
  const pending = useRef(null);
  const leaving = useRef(false);
  useLayoutEffect(() => { leaving.current = false; }, [page]);
  const {exit} = useApp();
  const [cli] = useState(archilCli);
  useEffect(() => () => pending.current?.abort(), []);

  async function request(title, action) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    let browser = false;
    setPage({step:'pending', title});
    try {
      const next = await action(controller.signal, () => {
        browser = true;
        setPage({step:'pending', title:'Waiting for approval', browser});
      });
      controller.signal.throwIfAborted();
      if (next.step === 'result') {
        if ((!next.profile && !next.summary.visible) || next.summary.preserve) {
          next.unsaved = 'Last Disk unchanged.';
        } else {
          try { rememberDisk(next.disk); }
          catch { next.unsaved = 'Choice could not be saved.'; }
        }
      }
      setPage(next);
    } catch (error) {
      if (!controller.signal.aborted) {
        const message = error instanceof SetupError ? error.message : 'Check your settings and try again.';
        setPage({step:'error', message, browser});
      }
    } finally {
      if (pending.current === controller) pending.current = null;
    }
  }

  async function browse(profile, signal) {
    const {account, disks} = await cli.browse(profile, signal);
    if (!disks.length) throw new SetupError('No Disks in this region. Try another profile or stay local.');
    return chooseDisk(disks, {profile, account});
  }

  function select() {
    const {step, index} = page;
    if (step === 'home') {
      if (index === 0) return request('Finding profiles', async signal => {
        const profiles = await cli.profiles(signal);
        if (!profiles.length) throw new SetupError('No saved profiles. Try browser sign-in or a private key.');
        return {step:'profiles', profiles, index:Math.max(0, profiles.findIndex(p => p.current))};
      });
      if (index === 1) {
        const message = cli.profileConflict();
        return setPage(message ? {step:'error', message} : {step:'consent'});
      }
      if (index === 2) return setPage(chooseDisk(privateDisks()));
      return onClose();
    }
    if (step === 'profiles') return request('Checking profile', signal => browse(page.profiles[index], signal));
    if (step === 'disks' && page.disks[index] && page.disks[index].available !== false) {
      return setPage({step:'review', disk:page.disks[index], previous:page, profile:page.profile});
    }
    if (step === 'error') setPage(home());
  }

  function verify() {
    return request('Checking Disk access', async signal => {
      const {profile, disk, previous} = page;
      const target = profile ? await cli.verify(profile, disk, signal) : disk;
      const runners = await checkRunners(target, signal);
      return {step:'result', profile, account:previous.account, disk:target, runners, summary:summarizeRunners(runners)};
    });
  }

  const view = screen(page, width);
  const choices = view.choices || [];
  const wrap = lines => lines.flatMap(line => wrapParagraph(line, width));
  const lines = wrap(view.lines);
  const footer = wrap(view.footer);
  const visible = Math.max(1, height - footer.length - 1);
  const overflow = Math.max(0, lines.length - visible);
  const top = Math.min(page.top || 0, overflow);
  if (overflow) footer[footer.length - 1] = '↑↓ Scroll · Esc Back';
  const small = width < 30 || height < 14;
  usePaste(() => {
    if (!active || !canHandleInput() || leaving.current || pending.current) return;
    if (page.step === 'consent' || page.step === 'review') setPage({...page, ignoredPaste:true});
  }, {isActive:active});
  useInput((input, key) => {
    if (!active || !canHandleInput() || leaving.current || key.eventType === 'release' ||
        key.ctrl || key.meta || key.super || key.hyper) return;
    if (key.escape || key.tab || input === 'q') {
      leaving.current = true;
      pending.current?.abort();
      if (key.tab) return (onSwitch || onClose)();
      if (input === 'q') return exit();
      if (small || ['home','result','error'].includes(page.step)) return onClose();
      if (page.step === 'pending') return setPage({step:'error', message:'Cancelled.', browser:page.browser});
      return setPage(page.previous || home());
    }
    if (small || pending.current || page.step === 'pending') return;
    if ((page.step === 'result' || page.step === 'steps' || (page.step === 'disks' && !page.profile)) &&
        (input === '1' || input === '2')) {
      leaving.current = true;
      return setPage({step:'steps', runner:input === '1' ? 'app' : 'job', previous:page.previous || page});
    }
    if (input === 'c' && page.step === 'result') return setPage(home());
    const step = key.downArrow || input === 'j' ? 1 : key.upArrow || input === 'k' ? -1 : 0;
    if (step && overflow) {
      return setPage(p => ({...p, top:Math.max(0, Math.min(overflow, (p.top || 0) + step))}));
    }
    if (step && choices.length) {
      // One input batch can contain movement and Enter before React commits the new choice.
      leaving.current = true;
      return setPage(p => ({...p, index:Math.max(0, Math.min(choices.length - 1, p.index + step))}));
    }
    if (key.eventType === 'repeat' || key.shift) return;
    if (page.step === 'consent' && input === 'b') {
      return request('Checking Archil CLI', async (signal, onStart) => {
        const profile = await cli.login(signal, onStart);
        signal.throwIfAborted();
        setPage({step:'pending', title:'Checking approved profile', browser:true, approved:true});
        return browse(profile, signal);
      });
    }
    if (page.step === 'review' && input === 'v') return verify();
    if (key.return) select();
  });

  if (small) return h(Text, null, 'Enlarge to 34×18 · Esc back');
  const before = lines.slice(top, top + visible);
  const after = wrap(view.after || []);
  const room = height - footer.length - before.length - after.length - 1;
  const start = Math.max(0, (page.index || 0) - room + 1);
  const text = (line, i) => h(Text, {key:i, wrap:'truncate-end'}, line || ' ');
  return h(Box, {width, height, flexDirection:'column', overflow:'hidden'},
    h(Text, {bold:true, color:accent}, view.title),
    before.map(text),
    choices.slice(start, start + room).map((label, i) => {
      const selected = start + i === page.index;
      return h(Text, {key:i, bold:selected, color:selected ? accent : undefined, wrap:'truncate-end'},
        (selected ? '› ' : '  ') + rowText(label, width - 2));
    }),
    after.map(text),
    h(Box, {marginTop:'auto', flexDirection:'column'},
      footer.map((line, i) => h(Text, {key:i, color:accent, wrap:'truncate-end'}, line))));
}
