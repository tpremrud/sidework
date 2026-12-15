import assert from 'node:assert/strict';
import {mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, statSync, symlinkSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {positionFor, resumeLine} from '../reading-position.mjs';

function library(t) {
  const dir = mkdtempSync(join(tmpdir(), 'sidework-position-'));
  const previous = process.env.SIDEWORK_DATA_DIR;
  process.env.SIDEWORK_DATA_DIR = dir;
  t.after(() => {
    if (previous === undefined) delete process.env.SIDEWORK_DATA_DIR;
    else process.env.SIDEWORK_DATA_DIR = previous;
    rmSync(dir, {recursive: true, force: true});
  });
  return join(dir, 'positions');
}

const url = 'https://example.org/article?edition=1';
const reading = {body: ['First paragraph', 'The second paragraph continues here.']};

test('only the same article and body version resume at the saved word after reflow', t => {
  const dir = library(t);
  const mark = positionFor(url, reading);
  assert.equal(mark.load(), null);
  mark.save({block: 'p1', offset: 21});
  const [file] = readdirSync(dir);
  const path = join(dir, file);
  assert.equal(statSync(path).mode & 0o077, 0);
  assert.doesNotMatch(file + readFileSync(path, 'utf8'), /example|paragraph|edition/);
  const restored = positionFor(url, reading).load();
  const lines = [
    {block: 'p0', offset: 0},
    {block: 'p1', offset: 0},
    {block: 'p1', offset: 11},
    {block: 'p1', offset: 31},
  ];
  assert.equal(resumeLine(lines, restored), 2);
  assert.equal(positionFor(url + '2', reading).load(), null);
  assert.equal(positionFor(url, {body: ['New edition']}).load(), null);
  assert.equal(resumeLine(lines, {block: 'gone', offset: 0}), 0);
});

test('paging through a temporary link-only fallback leaves the article bookmark intact', t => {
  library(t);
  positionFor(url, reading).save({block: 'p1', offset: 13});
  positionFor(url).save({block: 'original', offset: 5});
  assert.equal(positionFor(url, reading).load()?.offset, 13);
  assert.equal(positionFor(url).load()?.offset, 5);
});

test('a corrupt bookmark can be replaced without surfacing its contents', t => {
  const dir = library(t);
  const mark = positionFor(url, reading);
  mark.save({block: 'p0', offset: 4});
  writeFileSync(join(dir, readdirSync(dir)[0]), 'PRIVATE TEST');
  assert.equal(mark.load().warning, 'Could not load position.');
  mark.save({block: 'p1', offset: 3});
  assert.equal(positionFor(url, reading).load().offset, 3);
  assert.equal(readdirSync(dir).length, 1);
});

test('a replaced positions directory cannot move a saved place outside this library', t => {
  const dir = library(t);
  const mark = positionFor(url, reading);
  mark.save({block: 'p0', offset: 4});
  const moved = dir + '-moved';
  renameSync(dir, moved);
  symlinkSync(moved, dir, 'dir');
  assert.equal(mark.load()?.warning, 'Could not load position.');
  assert.throws(() => mark.save({block: 'p1', offset: 9}));
  unlinkSync(dir);
  renameSync(moved, dir);
  assert.equal(mark.load()?.offset, 4);
  mark.save({block: 'p1', offset: 9});
  assert.equal(mark.load()?.offset, 9);
});
