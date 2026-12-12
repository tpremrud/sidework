import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {listApps, registerApp} from '../apps/registry.mjs';
import {openOriginal} from './open-original.mjs';

const controller = fileURLToPath(new URL('../apps/archil.mjs', import.meta.url));

function launch(action, app, onReady, onFailure) {
  const child = spawn(process.execPath, [controller, action, app.root], {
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

export function useAppPreviews(active, viewingId, setNotice) {
  const [apps, setApps] = useState([]);
  const [registryLoaded, setRegistryLoaded] = useState(false);
  const [registryError, setRegistryError] = useState('');
  const [request, setRequest] = useState(null);
  const pending = useRef(null);
  const lastOpen = useRef(null);

  function updateRequest(value) {
    pending.current = value;
    setRequest(value);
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
          setApps(listed.map(app => ({...app, ...readEvents(app.events, 'time')})));
          setRegistryError(skipped ? skipped + ' app registration' + (skipped === 1 ? '' : 's') + ' could not be read.' : '');
        }
      } catch {
        if (alive) setRegistryError('Could not refresh registered apps.');
      } finally {
        reading = false;
        if (alive) setRegistryLoaded(true);
      }
    }
    refresh();
    const timer = setInterval(refresh, 1000);
    return () => {alive = false; clearInterval(timer);};
  }, [active]);

  async function present(app) {
    if (lastOpen.current?.id === app.id && lastOpen.current.url === app.url && Date.now() - lastOpen.current.time < 1000) return;
    lastOpen.current = {id: app.id, url: app.url, time: Date.now()};
    try {
      await showPreview(app.url);
      setNotice('Opened ' + app.name + '.');
    } catch (error) {
      setNotice(error.message);
    }
  }

  useLayoutEffect(() => {
    if (!request) return;
    if ((!active || viewingId !== request.id) && request.present) {
      request.present = false;
      setNotice('');
    }
    const app = apps.find(item => item.id === request.id);
    if (!app) return;
    if (request.action === 'stop' && app.status === 'stopped') {
      updateRequest(null);
      if (request.present) setNotice('Sandbox stopped.');
    } else if (app.status === 'error' && app.events.at(-1)?.time !== request.lastEvent) {
      updateRequest(null);
      if (request.present) setNotice(app.events.at(-1)?.detail || 'Preview unavailable. Open the trace for details.');
    }
  }, [active, apps, viewingId, request]);

  function run(action, app) {
    if (!app || pending.current?.id === app.id) return;
    const current = {id: app.id, action, present:true, lastEvent: app.events.at(-1)?.time};
    updateRequest(current);
    setNotice(action === 'stop' ? 'Stopping sandbox…' : 'Opening private preview…');
    launch(action, app, address => {
      if (pending.current !== current) return;
      updateRequest(null);
      if (current.present) present({...app, url: address});
    }, error => {
      if (pending.current !== current) return;
      updateRequest(null);
      if (current.present) setNotice(error.message);
    });
  }

  async function addApp(folder) {
    const app = await registerApp(folder);
    setApps((await listApps()).map(item => ({...item, ...readEvents(item.events, 'time')})));
    return app;
  }

  return {apps, registryError, registryLoaded, request, run, addApp};
}
