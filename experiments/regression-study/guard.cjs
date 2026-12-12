// Keep the terminal's real render and key handlers. Only the read-only double can start.
const {appendFileSync} = require('node:fs')
const {syncBuiltinESMExports} = require('node:module')
const child = require('node:child_process')
const net = require('node:net')
const dgram = require('node:dgram')
function deny() {
  appendFileSync(process.env.HOME + '/audit', 'blocked\n')
  throw new Error('Outside the local fixture')
}
const execFile = child.execFile
for (const name of ['exec', 'execSync', 'execFileSync', 'fork', 'spawn', 'spawnSync']) {
  child[name] = deny
}
child.execFile = (file, args, options, callback) => {
  if (file !== process.env.SIDEWORK_PYTHON || options?.shell) return deny()
  return execFile(file, args, options, callback)
}
net.Socket.prototype.connect = net.connect = net.createConnection = deny
dgram.createSocket = deny
global.fetch = undefined
syncBuiltinESMExports()
