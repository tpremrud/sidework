import {spawnSync} from 'node:child_process';
import {createHash, randomInt} from 'node:crypto';
import {lstatSync, readFileSync} from 'node:fs';
import React, {useEffect, useMemo, useState} from 'react';
import {Box, Text, useApp, useIsScreenReaderEnabled, useStdout} from 'ink';

const esc = '\x1b';
const kitty = (params, data = '') => `${esc}_G${params};${data}${esc}\\`;

export function supportsGraphics(stdout) {
  const env = process.env;
  if (!stdout.isTTY || env.SIDEWORK_GRAPHICS === 'text' || env.TMUX || env.STY) return false;
  return env.SIDEWORK_GRAPHICS === 'kitty' || env.TERM_PROGRAM?.toLowerCase() === 'rex' ||
    env.TERM === 'xterm-rex' || env.TERM === 'xterm-kitty';
}

export function reviewedPng(reading) {
  if (!reading?.imageHash) return null;
  try {
    const file = lstatSync(reading.imagePath);
    if (!file.isFile() || file.size > 1024 * 1024) return null;
    const png = readFileSync(reading.imagePath);
    return createHash('sha256').update(png).digest('hex') === reading.imageHash ? png : null;
  } catch {
    return null;
  }
}

function loadPng(png, id) {
  try {
    if (png.length < 24 || !png.subarray(0, 8).equals(Buffer.from('89504e470d0a1a0a', 'hex'))) return null;
    const width = png.readUInt32BE(16);
    const height = png.readUInt32BE(20);
    if (!width || !height) return null;
    const data = png.toString('base64');
    const chunks = [];
    for (let i = 0; i < data.length; i += 4096) {
      const params = i === 0 ? `a=t,f=100,i=${id},` : '';
      const more = i + 4096 < data.length ? 1 : 0;
      chunks.push(kitty(`${params}q=2,m=${more}`, data.slice(i, i + 4096)));
    }
    return {transmission: chunks.join(''), aspect: width / height};
  } catch {
    return null;
  }
}

// libghostty can stretch an image when both placement dimensions are set.
// Read the PTY's pixel and cell dimensions directly so we can fit the
// still by specifying only its width. Some PTYs report zero pixels. In that
// case square cells give a conservative bound for ordinary terminal fonts.
function cellHeightToWidth(stdout) {
  if (!Number.isInteger(stdout.fd)) return 1;
  const query = [
    'import fcntl, struct, termios',
    'rows, cols, w, h = struct.unpack("HHHH", fcntl.ioctl(0, termios.TIOCGWINSZ, bytes(8)))',
    'print((h / rows) / (w / cols) if min(rows, cols, w, h) > 0 else 1)',
  ].join('\n');
  const result = spawnSync('python3', ['-c', query], {
    stdio: [stdout.fd, 'pipe', 'ignore'], encoding: 'utf8', timeout: 350,
  });
  const ratio = Number(result.stdout);
  return Number.isFinite(ratio) && ratio > 0 ? ratio : 1;
}

// Ink owns the text frame. Write the still only after its frame flushes, then
// restore the cursor that Ink uses as the origin of its next frame update.
export function ArticleImage({png, alt, width, height, top, left}) {
  const {stdout} = useStdout();
  const {waitUntilRenderFlush} = useApp();
  const screenReader = useIsScreenReaderEnabled();
  const [id] = useState(() => randomInt(1, 0xffffffff));
  const graphics = supportsGraphics(stdout) && !screenReader;
  const image = useMemo(() => graphics && png ? loadPng(png, id) : null, [graphics, png, id]);
  const cellRatio = useMemo(() => image ? cellHeightToWidth(stdout) : 1,
    [image, stdout, stdout.columns, stdout.rows]);
  const columns = image ? Math.min(width, Math.floor(height * cellRatio * image.aspect)) : 0;
  const fits = columns > 0 && height > 0 && top >= 1 && left >= 1;

  // A fullscreen text repaint can erase a placement, even when its dimensions
  // are unchanged (e.g. the reader displays feedback for "open original").
  useEffect(() => {
    if (!image || !fits) return;
    let active = true;
    let placed = false;
    void waitUntilRenderFlush().then(() => {
      if (!active || stdout.destroyed) return;
      // With only c set, the terminal computes the other axis from the PNG.
      const place = kitty(`a=p,i=${id},p=1,c=${columns},C=1,q=2`);
      stdout.write(`${image.transmission}${esc}7${esc}[${top};${left}H${place}${esc}8`);
      placed = true;
    });
    return () => {
      active = false;
      if (placed && !stdout.destroyed) stdout.write(kitty(`a=d,d=I,i=${id},q=2`));
    };
  });

  return React.createElement(Box, {width, height, flexShrink: 0, overflow: 'hidden'},
    image ? null : React.createElement(Text, {dimColor: true},
      graphics ? 'Still unavailable. ' + alt : alt));
}
