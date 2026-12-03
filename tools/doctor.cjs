// Read-only, dependency-free initial hardware snapshot. No network access.
const os = require('node:os');
const fs = require('node:fs');
const { spawnSync } = require('node:child_process');
function command(program, args) {
  const result = spawnSync(program, args, { encoding: 'utf8', windowsHide: true, timeout: 5000 });
  return result.status === 0 ? result.stdout.trim() : 'unavailable';
}
const disk = fs.statfsSync(process.cwd());
console.log(JSON.stringify({
  capturedAt: new Date().toISOString(), os: os.version(), release: os.release(),
  cpu: os.cpus()[0]?.model, logicalCpus: os.cpus().length,
  ramTotalBytes: os.totalmem(), ramFreeBytes: os.freemem(),
  diskFreeBytes: disk.bavail * disk.bsize,
  node: process.version,
  gpu: command('nvidia-smi', ['--query-gpu=name,memory.total,memory.free,driver_version', '--format=csv']),
  python: command('python', ['--version']),
  ffmpeg: command('ffmpeg', ['-version']).split('\n')[0],
  ollama: command('ollama', ['--version']),
}, null, 2));
