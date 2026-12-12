import {chmodSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync, symlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import assert from 'node:assert/strict';
import {lastDisk, rememberDisk} from '../archil-selection.mjs';

test('restart keeps only a private Disk reference and never restores a verified status', t => {
  const root = mkdtempSync(join(tmpdir(),'selection-'));
  t.after(() => rmSync(root, {recursive:true, force:true}));
  assert.equal(lastDisk(root), null);
  const target = {id:'dsk-1234',region:'aws-us-east-1'};
  rememberDisk({...target, organization:'hidden', key:'do not store', verified:true}, root);
  assert.deepEqual(lastDisk(root), target);
  const [file] = readdirSync(root);
  const path = join(root,file);
  assert.deepEqual(JSON.parse(readFileSync(path)), target);
  assert.equal(statSync(path).mode & 0o777, 0o600);
  chmodSync(path, 0o644);
  assert.equal(lastDisk(root), null);
  rememberDisk({...target,id:'dsk-abcd'}, root);
  assert.equal(lastDisk(root).id, 'dsk-abcd');
  writeFileSync(path,'hidden bad json');
  assert.equal(lastDisk(root), null);
  rmSync(path);
  symlinkSync(join(root,'other'),path);
  assert.equal(lastDisk(root), null);
});
