// Real-browser frame-rate and layout-parity measurement for 1000 trees.
// Usage: node tools/measure_fps.mjs <path-to-1000-tree-submissions.json>
// Uses local Microsoft Edge in headless mode via Chrome DevTools Protocol.

import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const EDGE_CANDIDATES = [
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  '/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/c/Program Files/Microsoft/Edge/Application/msedge.exe'
];
const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const submissionsPath = process.argv[2];
if (!submissionsPath || !fs.existsSync(submissionsPath)) {
  console.error('missing submissions path');
  process.exit(2);
}
const edge = EDGE_CANDIDATES.find(p => fs.existsSync(p));
if (!edge) {
  console.log(JSON.stringify({ error: 'No local Microsoft Edge found; FPS not measured' }));
  process.exit(3);
}

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const port = srv.address().port;
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'gforest-bench-'));
fs.copyFileSync(path.join(ROOT, 'index.html'), path.join(tmpDir, 'index.html'));
fs.copyFileSync(submissionsPath, path.join(tmpDir, 'submissions.json'));

const httpPort = await freePort();
const cdpPort = await freePort();
const server = http.createServer((req, res) => {
  const name = req.url === '/' ? '/index.html' : req.url.split('?')[0];
  const file = path.join(tmpDir, path.basename(name));
  if (!fs.existsSync(file)) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'Content-Type': name.endsWith('.json') ? 'application/json; charset=utf-8' : 'text/html; charset=utf-8' });
  fs.createReadStream(file).pipe(res);
});
await new Promise(resolve => server.listen(httpPort, '127.0.0.1', resolve));

const browser = spawn(edge, [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
  '--disable-extensions', '--disable-background-networking',
  '--remote-debugging-port=' + cdpPort,
  '--user-data-dir=' + path.join(tmpDir, 'profile'),
  'about:blank'
], { stdio: 'ignore' });

const sleep = ms => new Promise(r => setTimeout(r, ms));
let ws, nextId = 1;
const pending = new Map();
function call(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}
function onMessage(ev) {
  const msg = JSON.parse(ev.data);
  if (msg.id && pending.has(msg.id)) {
    const p = pending.get(msg.id);
    pending.delete(msg.id);
    if (msg.error) p.reject(new Error(msg.error.message));
    else p.resolve(msg.result);
  }
}
async function connect() {
  for (let i = 0; i < 80; i++) {
    try {
      const r = await fetch('http://127.0.0.1:' + cdpPort + '/json/list');
      const list = await r.json();
      const page = list.find(t => t.type === 'page');
      if (page && page.webSocketDebuggerUrl) {
        ws = new WebSocket(page.webSocketDebuggerUrl);
        ws.addEventListener('message', onMessage);
        await new Promise((resolve, reject) => {
          ws.addEventListener('open', resolve, { once: true });
          ws.addEventListener('error', reject, { once: true });
        });
        return;
      }
    } catch (_) {}
    await sleep(150);
  }
  throw new Error('Edge CDP endpoint unavailable');
}
async function evaluate(expression, awaitPromise = false) {
  const r = await call('Runtime.evaluate', { expression, awaitPromise, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + ' ' + (r.exceptionDetails.exception?.description || ''));
  return r.result.value;
}

try {
  await connect();
  await call('Page.enable');
  await call('Runtime.enable');
  await call('Page.navigate', { url: 'http://127.0.0.1:' + httpPort + '/index.html' });
  let loaded = false;
  for (let i = 0; i < 60; i++) {
    try {
      loaded = await evaluate('Boolean(window.__forest && window.__forest.state.placed.length === 1000)');
      if (loaded) break;
    } catch (_) {}
    await sleep(150);
  }
  if (!loaded) throw new Error('frontend did not load 1000 trees');

  const bench = await evaluate(`(async () => {
    const f = window.__forest;
    const frames = 160;
    let count = 0;
    const pages = f.state.viewPages;
    let cursor = 0;
    const t0 = performance.now();
    await new Promise(resolve => {
      function step() {
        count++;
        if (count % 12 === 0 && pages.length > 1) {
          f.state.cursor = cursor % pages.length;
          f.refresh();
          cursor++;
        }
        if (count >= frames) resolve();
        else requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    });
    const seconds = (performance.now() - t0) / 1000;
    return {
      fps: count / seconds,
      frames: count,
      seconds,
      domNodes: document.querySelectorAll('#trees .tree').length,
      layout: f.state.placed.map(t => ({
        id: t.id, page: t.page, band: t.band, col: t.col, cell: t.cell,
        x: t.x, y: t.y, scale: t.scale, colorHex: t.colorHex,
        trunk: t.trunk, layers: t.layers, angle: t.angle,
        halfCrown: t.halfCrown, xJitter: t.xJitter, lean: t.lean,
        variant: t.variant, totalHeight: t.totalHeight
      }))
    };
  })()`, true);
  console.log(JSON.stringify(bench));
} catch (err) {
  console.log(JSON.stringify({ error: String(err && err.message || err) }));
  process.exitCode = 1;
} finally {
  if (ws) ws.close();
  browser.kill();
  server.close();
  try { fs.rmSync(tmpDir, { recursive: true, force: true }); } catch (_) { /* Edge may still hold a crashpad file */ }
}
