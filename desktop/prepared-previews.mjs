import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {getApp, listApps, registerApp} from '../apps/registry.mjs';
import {openOriginal} from './open-original.mjs';

const changedApp = 'App changed. Review it in Projects and open again.';

async function stillRegistered(app) {
  const current = await getApp(app.root).catch(() => null);
  return current?.id === app.id && current?.version === app.version;
}

const controller = fileURLToPath(new URL('../apps/archil.mjs', import.meta.url));

function launch(action, app, onReady, onFailure) {
  const args = [controller, action, app.root];
  if (action === 'open') args.push(app.version);
  const child = spawn(process.execPath, args, {
    detached: true, stdio: ['ignore', 'ignore', 'ignore', 'ipc'],
  });
  let replied = false;
  child.on('message', message => {
    if (replied) return;
    if (message?.type === 'preview-ready') {
      replied = true;
      onReady(message.url);
    } else if (message?.type === 'preview-error') {
      replied = true;
      onFailure(new Error(message.message || 'Preview unavailable.'));
    }
  });
  child.once('error', onFailure);
  child.once('exit', (code, signal) => {
    if (!replied && (action === 'open' || signal || code !== 0)) {
      onFailure(new Error('App ' + action + ' failed. Open the trace for details.'));
    }
  });
  child.channel?.unref();
  child.unref();
}

async function showPreview(address) {
  const url = new URL(address);
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' ||
      !url.port || url.username || url.password) {
    throw new Error('The preview needs a private tunnel on this Mac.');
  }
  await openOriginal(url.href, {foreground: true});
}

export function appAction(status) {
  if (status === 'stopped') return 'Resume app';
  if (status === 'error') return 'Retry open';
  return 'Open app';
}

export function readEvents(value, timeKey) {
  if (!Array.isArray(value)) return {events:[], invalidEvents:true};
  const events = value.filter(event => typeof event?.phase === 'string' && /[^\p{Cc}\p{Cf}\s]/u.test(event.phase) &&
    (event.detail == null || typeof event.detail === 'string') &&
    typeof event[timeKey] === 'string' && Number.isFinite(Date.parse(event[timeKey])) &&
    (timeKey !== 'at' || (Number.isSafeInteger(event.attempt) && event.attempt > 0)));
  return {events, invalidEvents:events.length !== value.length};
}

function withHistory(app) {
  return {...app, ...readEvents(app.events, 'time')};
}

export function useAppPreviews(active, viewingId, setNotice) {
  const [apps, setApps] = useState([]);
  const [registryLoaded, setRegistryLoaded] = useState(false);
  const [registryError, setRegistryError] = useState('');
  // Several apps can be starting, but only the request the reader stayed on may open a browser.
  const pending = useRef(new Map());
  const [pendingIds, setPendingIds] = useState(new Set());
  const foreground = useRef(null);
  const lastOpen = useRef(null);

  function finish(request, message = '') {
    if (pending.current.get(request.id) !== request) return;
    pending.current.delete(request.id);
    setPendingIds(new Set(pending.current.keys()));
    if (foreground.current === request) {
      foreground.current = null;
      setNotice(message);
    }
  }

  useEffect(() => {
    if (!active) return;
    let alive = true;
    let reading = false;
    async function refresh() {
      if (reading) return;
      reading = true;
      try {
        let skipped = 0;
        const listed = await listApps(count => { skipped = count; });
        if (alive) {
          setApps(listed.map(withHistory));
          setRegistryError(skipped ? skipped + ' app registration' + (skipped === 1 ? '' : 's') + ' could not be read.' : '');
        }
      } catch {
        if (alive) {
          setApps([]);
          setRegistryError('Could not refresh registered apps.');
        }
      } finally {
        reading = false;
        if (alive) setRegistryLoaded(true);
      }
    }
    refresh();
    const timer = setInterval(refresh, 1000);
    return () => {alive = false; clearInterval(timer);};
  }, [active]);

  async function present(request, app, url) {
    if (!await stillRegistered(app)) return finish(request, changedApp);
    if (foreground.current !== request) return finish(request);
    const recent = lastOpen.current;
    try {
      if (recent?.id !== app.id || recent.url !== url || Date.now() - recent.time >= 1000) {
        await showPreview(url);
        lastOpen.current = {id:app.id, url, time:Date.now()};
      }
      finish(request, 'Opened ' + app.name + '.');
    } catch (error) {
      finish(request, error.message);
    }
  }

  useLayoutEffect(() => {
    const current = foreground.current;
    const replaced = current?.action === 'open' &&
      !apps.some(app => app.id === current.id && app.version === current.version);
    if (current && (!active || viewingId !== current.id || replaced)) {
      foreground.current = null;
      setNotice('');
    }
    for (const request of pending.current.values()) {
      const app = apps.find(item => item.id === request.id);
      if (!app) continue;
      if (request.action === 'stop' && app.status === 'stopped') {
        finish(request, 'Sandbox stopped.');
      } else if (app.status === 'error' && app.events.at(-1)?.time !== request.lastEvent) {
        const detail = !app.invalidEvents && app.events.at(-1)?.detail;
        finish(request, detail || 'Preview unavailable. Open the trace for details.');
      }
    }
  }, [active, apps, viewingId, pendingIds]);

  async function run(action, app) {
    if (!app || pending.current.has(app.id)) return;
    const request = {id:app.id, version:app.version, action, lastEvent:app.events.at(-1)?.time};
    pending.current.set(app.id, request);
    setPendingIds(new Set(pending.current.keys()));
    foreground.current = request;
    setNotice(action === 'stop' ? 'Stopping sandbox…' : 'Opening private preview…');
    if (action === 'open' && !await stillRegistered(app)) return finish(request, changedApp);
    launch(action, app, url => present(request, app, url), error => finish(request, error.message));
  }

  async function addApp(folder) {
    const app = await registerApp(folder);
    setApps((await listApps()).map(withHistory));
    return app;
  }

  return {apps, registryError, registryLoaded, pendingIds, run, addApp};
}
