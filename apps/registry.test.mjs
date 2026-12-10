import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtemp, mkdir, readFile, rm, symlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { getApp, listApps, registerApp } from './registry.mjs';

test('two projects with the same name keep independent, pinned imports', async t => {
  const temp = await mkdtemp(join(tmpdir(), 'sidework-app-test-'));
  t.after(() => rm(temp, { recursive: true, force: true }));
  const previous = process.env.SIDEWORK_DATA_DIR;
  process.env.SIDEWORK_DATA_DIR = join(temp, 'library');
  t.after(() => { if (previous === undefined) delete process.env.SIDEWORK_DATA_DIR; else process.env.SIDEWORK_DATA_DIR = previous; });
  const manifest = { name: 'My project', image: 'node:24-bookworm', command: 'node main.mjs', port: 3000, files: ['main.mjs'], saveFile: 'state.json' };
  const roots = [join(temp, 'one'), join(temp, 'two')];
  for (const root of roots) {
    await mkdir(root);
    await writeFile(join(root, 'sidework-app.json'), JSON.stringify(manifest));
    await writeFile(join(root, 'main.mjs'), 'initial');
  }
  const apps = await Promise.all(roots.map(registerApp));
  assert.notEqual(apps[0].id, apps[1].id);
  assert.equal(apps[0].version, apps[1].version);
  assert.equal((await listApps()).length, 2);
  const root = apps[0].root;
  await writeFile(join(root, 'main.mjs'), 'updated');
  assert.equal(await readFile(join((await getApp(root)).sourceDir, 'main.mjs'), 'utf8'), 'initial');
  const next = await registerApp(root);
  assert.notEqual(next.version, apps[0].version);
  assert.equal(next.id, apps[0].id);
  assert.equal((await registerApp(root)).version, next.version);
  await symlink(join(roots[1], 'main.mjs'), join(root, 'outside'));
  for (const file of ['outside', '../two/main.mjs', '/etc/hosts']) {
    await writeFile(join(root, 'sidework-app.json'), JSON.stringify({ ...manifest, files: [file] }));
    await assert.rejects(registerApp(root));
    assert.equal((await getApp(root)).version, next.version);
  }
  await writeFile(join(apps[1].dir, 'app.json'), 'broken');
  let skipped;
  const remaining = await listApps(count => { skipped = count; });
  assert.deepEqual(remaining.map(item => item.id), [next.id]);
  assert.equal(skipped, 1);
});
