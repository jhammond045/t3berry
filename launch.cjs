#!/usr/bin/env node
const {spawn} = require('node:child_process');
const path = require('node:path');
if (process.platform !== 'linux' && process.platform !== 'darwin') {
  console.error('T3Berry Gateway supports Linux and macOS.');
  process.exit(1);
}
const child = spawn('/bin/bash', [path.join(__dirname, 't3berry'), ...process.argv.slice(2)], {stdio:'inherit'});
for (const sig of ['SIGINT','SIGTERM']) process.on(sig, () => child.kill(sig));
child.on('error', (err) => { console.error(err.message); process.exitCode = 1; });
child.on('exit', (status, signal) => { process.exitCode = status ?? (signal === 'SIGINT' ? 130 : 1); });
