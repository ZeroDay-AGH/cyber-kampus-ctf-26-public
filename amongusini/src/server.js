'use strict';
// Lean per-instance game server: static files + one WebSocket "session" per
// connection. All rendering, input handling and (honest-client) collision
// live in the browser; the server only validates what the client claims and
// emits events. The actual rules live in ./mode.js (one file per challenge).
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const { WebSocketServer } = require('ws');
const mode = require('./mode.js');
const Net = require('./public/net.js'); // the same transport the browser runs (part 2 only)

const PORT = +process.env.PORT || 8080;
const PUB = path.join(__dirname, 'public');
const FLAG = (() => {
  try { return fs.readFileSync(process.env.FLAG_FILE || '/flag.txt', 'utf8').trim(); }
  catch { return 'zeroday{local_flag_for_testing}'; }
})();

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css', '.txt': 'text/plain' };

const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (p === '/') p = '/index.html';
  const f = path.normalize(path.join(PUB, p));
  if (!f.startsWith(PUB + path.sep) || !fs.existsSync(f) || !fs.statSync(f).isFile()) {
    res.writeHead(404); return res.end('not found');
  }
  res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'application/octet-stream',
    'cache-control': 'no-store' });
  fs.createReadStream(f).pipe(res);
});

const wss = new WebSocketServer({ server, path: '/ws', maxPayload: 4096 });
let active = null; // one live game per instance; a new tab replaces the old one

wss.on('connection', (ws) => {
  if (active) { try { active.ws.close(4000, 'replaced'); } catch {} active.stop(); }
  // Secure modes (part 2) get a per-session key handed out in the plain 'init' frame; every later
  // server->client frame is XOR-encoded binary and every 'pos'/'shoot' must carry a valid MAC and a
  // rising sequence number. Plain modes (part 1) keep readable JSON.
  const secure = !!mode.secure;
  const keyHex = secure ? Net.randKeyHex() : null, key = secure ? Net.keyFromHex(keyHex) : null;
  let outCtr = 0, lastSeq = -1;
  const send = (o) => {
    if (ws.readyState !== 1) return;
    if (!secure || o.t === 'init') { if (secure && o.t === 'init') o.key = keyHex; ws.send(JSON.stringify(o)); }
    else ws.send(Net.encode(key, outCtr++, o));
  };
  const s = mode.create({ send, flag: FLAG });
  // Fixed-rate tick with drift compensation: setInterval alone runs late by up to
  // one OS timer quantum per tick (20 Hz turns into ~16 Hz on Windows).
  const period = 1000 / (mode.tickHz || 20);
  let timer = null, next = performance.now() + period;
  const loop = () => {
    try { s.tick(Date.now()); } catch (e) { console.error(e); }
    const t = performance.now();
    next += period; if (next < t) next = t;
    timer = setTimeout(loop, next - t);
  };
  if (s.tick) timer = setTimeout(loop, period);
  const stop = () => clearTimeout(timer);
  const sess = { ws, stop };
  active = sess;
  ws.on('message', (raw) => {
    let m; try { m = JSON.parse(raw.toString()); } catch { return; }
    if (!m || typeof m !== 'object' || typeof m.t !== 'string') return;
    if (secure && (m.t === 'pos' || m.t === 'shoot')) { // authenticate movement/fire: rising seq + valid MAC
      const n = m.n >>> 0;
      if (!(n > lastSeq) || (Net.mac(key, n, Net.canon(m)) >>> 0) !== (m.mac >>> 0)) return;
      lastSeq = n;
    }
    try { s.onMessage(m, Date.now()); } catch (e) { console.error(e); }
  });
  ws.on('close', () => { stop(); if (active === sess) active = null; });
});

server.listen(PORT, '0.0.0.0', () => console.log(`listening on :${PORT}`));
