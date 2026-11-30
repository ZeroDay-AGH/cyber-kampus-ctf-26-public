// Part 2 solver -- headless, no browser. Connects straight to a live instance over (w)ss and
// speaks the net.js secure transport itself: reads the session key from the plain `init`, decodes
// the binary `s` snapshots, and sends its own signed `pos`/`shoot`. Line-of-sight uses the shipped
// physics. This is the "reimplement the client from net.js + physics.js" solve.
//
//   node solve/part2_headless.mjs <ws(s) url> [host] [route] [attempts]
//     <url>      ws://127.0.0.1:8092/ws   (local)   or   wss://<vm-ip>:443/ws   (platform via Traefik)
//     [host]     TLS servername + HTTP Host header, for Traefik routing (default: localhost)
//     [route]    mid | catwalk            (default: mid)
//     [attempts] how many runs before giving up (default: 8)
//
// Needs the `ws` package (the server's own dependency) for custom TLS servername / Host header:
//   npm install ws        (or run from a build/<name>/src that already has it)
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(import.meta.url);
const pub = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'common', 'public');
const Net = require(path.join(pub, 'net.js'));
const P = require(path.join(pub, 'physics.js'));
const WS = require('ws');

const URL = process.argv[2] || 'ws://127.0.0.1:8092/ws';
const HOST = process.argv[3] || 'localhost';
const ROUTE = process.argv[4] || 'mid';
const ATTEMPTS = +(process.argv[5] || 8);
const ROUTES = {
  mid: [[0, 16.5], [0, 30], [0, 36.5], [3.5, 39], [3.5, 42], [3.5, 58], [3, 72], [0, 74.5], [0, 77.5], [-3, 88], [5.5, 88], [16.5, 90]],
  catwalk: [[0, 16.5], [0, 30], [0, 36.5], [3.5, 39], [3.5, 42], [3.5, 57], [8, 57.3], [8, 65], [7.5, 79], [7.5, 81.5], [9, 89.5], [16.5, 90]],
};

// ---- the aimbot: track bots from snapshots, shoot the soonest threat you have a head line to,
//      walk the route, back off when outgunned ------------------------------------------------
function makeBot(cfg, send) {
  const W = P.makeWorld(cfg.map), kinds = cfg.kinds, botKind = cfg.botKind;
  const route = [[cfg.a.x, cfg.a.z], ...(ROUTES[ROUTE] || ROUTES.mid)];
  const me = { x: cfg.a.x, y: cfg.a.y, z: cfg.a.z, vx: 0, vz: 0, vy: 0, on: true };
  const bots = new Map(), dead = new Set(), pending = [];
  let wi = 1, last = performance.now(), lastShot = -1e9, lastPos = 0, seq = 0, hp = cfg.hp, lastHurt = -1e9, retreatUntil = 0;
  const EYE = cfg.phys.EYE;

  function onServer(m) {
    if (m.t === 'hurt') { hp = m.hp; lastHurt = performance.now(); }
    else if (m.t === 's') {
      hp = m.hp; const seen = new Set(); const now = performance.now();
      for (let i = 0; i < m.b.length; i += 6) {
        const id = m.b[i], x = m.b[i + 1] / 100, y = m.b[i + 2] / 100, z = m.b[i + 3] / 100;
        if (dead.has(id)) continue; seen.add(id);
        let b = bots.get(id);
        if (!b) bots.set(id, b = { id, k: botKind[id], x, y, z, vx: 0, vz: 0, hp: kinds[botKind[id]].hp, ts: m.ts, t: now });
        else if (m.ts > b.ts) { const dt = (m.ts - b.ts) / 1000; if (dt > 0) { b.vx = (x - b.x) / dt; b.vz = (z - b.z) / dt; } }
        b.x = x; b.y = y; b.z = z; b.st = m.b[i + 4]; b.w = m.b[i + 5]; b.t = now; b.ts = m.ts;
      }
      for (const id of bots.keys()) if (!seen.has(id)) bots.delete(id);
    }
    else if (m.t === 'hit') { pending.shift(); const b = bots.get(m.id); if (b) b.hp = m.hp; }
    else if (m.t === 'kill') { pending.shift(); dead.add(m.id); bots.delete(m.id); }
    else if (m.t === 'miss') pending.shift();
    else if (m.t === 'fix') { me.x = m.x; me.y = m.y; me.z = m.z; }
  }

  // aim point on a bot we have line of sight to: head first (one-shot kill), then body; lead by its velocity
  function aim(b, now) {
    const K = kinds[b.k], age = (now - b.t) / 1000 + 0.02;
    const x = b.x + b.vx * age, z = b.z + b.vz * age, ex = me.x, ey = me.y + EYE, ez = me.z;
    const d = Math.hypot(x - ex, z - ez);
    if (d > cfg.range - 1 || d < 0.3) return null;
    const sx = (z - ez) / d * K.r * 0.6, sz = -(x - ex) / d * K.r * 0.6; // shoulder offsets, in case the centre line is blocked
    const hy = b.y + K.h * (cfg.dmg.headFrom + 1) / 2, by = b.y + K.h * 0.45;
    for (const [ox, oz, y, head] of [[0, 0, hy, 1], [sx, sz, hy, 1], [-sx, -sz, hy, 1], [0, 0, by, 0], [sx, sz, by, 0]])
      if (W.los(ex, ey, ez, x + ox, y, z + oz)) return { x: x + ox, y, z: z + oz, head, d };
    return null;
  }

  function tick() {
    const now = performance.now(), dt = Math.min(0.1, (now - last) / 1000); last = now;
    while (pending.length && now - pending[0].t > 500) pending.shift();
    const vis = [];
    for (const b of bots.values()) {
      const a = aim(b, now); if (!a) continue;
      let left = b.hp; for (const p of pending) if (p.id === b.id) left -= p.dmg; if (left <= 0) continue; // don't waste a shot on a bot already dying
      vis.push({ b, a, eta: b.st === 2 ? b.w - (now - b.t) : b.st === 0 ? 1500 : 350 }); // time until its shot
    }
    vis.sort((p, q) => p.eta - q.eta || p.a.d - q.a.d); // soonest threat, then nearest
    if (vis.length && now - lastShot >= 94) {
      const { b, a } = vis[0], dx = a.x - me.x, dy = a.y - (me.y + EYE), dz = a.z - me.z;
      send({ t: 'shoot', yaw: Math.atan2(dx, dz), pitch: Math.atan2(dy, Math.hypot(dx, dz)), x: me.x, y: me.y, z: me.z, n: ++seq });
      pending.push({ id: b.id, dmg: a.head ? cfg.dmg.head : cfg.dmg.body, t: now }); lastShot = now;
    }
    const outgunned = vis.length >= 3 && now - lastHurt < 400; if (outgunned) retreatUntil = now + 500;
    let tgt = null;
    if (now < retreatUntil && wi > 1) { tgt = route[wi - 1]; if (Math.hypot(tgt[0] - me.x, tgt[1] - me.z) < 0.3) { wi--; tgt = route[wi - 1]; } }
    else if (!vis.length) { tgt = route[wi]; if (Math.hypot(tgt[0] - me.x, tgt[1] - me.z) < 0.3 && wi < route.length - 1) tgt = route[++wi]; }
    let wx = 0, wz = 0; if (tgt) { const dx = tgt[0] - me.x, dz = tgt[1] - me.z, d = Math.hypot(dx, dz); if (d > 0.05) { wx = dx / d; wz = dz / d; } }
    P.stepPlayer(W, me, wx, wz, cfg.speed * 0.97, false, dt);
    if (now - lastPos >= 33) { send({ t: 'pos', x: me.x, y: me.y, z: me.z, n: ++seq }); lastPos = now; }
  }
  return { onServer, tick };
}

// ---- one attempt: fresh connection, play until flag / dead / timeout --------------------------
function attempt() {
  return new Promise((resolve) => {
    const ws = new WS(URL, { servername: HOST, rejectUnauthorized: false, headers: { Host: HOST }, perMessageDeflate: false });
    let key = null, sIn = 0, bot = null, cfg = null, timer = null, done = false;
    const finish = (r) => { if (done) return; done = true; clearInterval(timer); try { ws.close(); } catch {} resolve(r); };
    const sendUp = (o) => { try { if (o.t === 'pos' || o.t === 'shoot') o.mac = Net.mac(key, o.n >>> 0, Net.canon(o)); ws.send(JSON.stringify(o)); } catch {} };
    ws.on('open', () => ws.send(JSON.stringify({ t: 'hello' })));
    ws.on('message', (data, isBinary) => {
      if (!isBinary) { // only 'init' arrives in the clear; it carries the session key
        let m; try { m = JSON.parse(data.toString()); } catch { return; }
        if (m.t === 'init' && m.key) { key = Net.keyFromHex(m.key); cfg = m; ws.send(JSON.stringify({ t: 'start' })); }
        return;
      }
      let m; try { m = Net.decode(key, sIn++, data); } catch { return; }
      if (m.t === 'started') { cfg.botKind = m.bots; bot = makeBot(cfg, sendUp); clearInterval(timer); timer = setInterval(() => bot.tick(), 16); }
      if (bot) bot.onServer(m);
      if (m.t === 'flag') finish({ ok: true, flag: m.flag, hp: m.hp, kills: m.kills });
      else if (m.t === 'dead') finish({ ok: false, why: m.why, kills: m.kills });
    });
    ws.on('error', (e) => finish({ ok: false, why: 'wserror:' + (e.code || e.message) }));
    ws.on('close', () => finish({ ok: false, why: 'closed' }));
    setTimeout(() => finish({ ok: false, why: 'timeout' }), 90000);
  });
}

(async () => {
  for (let n = 1; n <= ATTEMPTS; n++) {
    const r = await attempt();
    if (r.ok) { console.log(`WIN attempt ${n}: ${r.flag} (hp ${r.hp}, kills ${r.kills})`); process.exit(0); }
    console.error(`attempt ${n}: ${r.why}${r.kills != null ? ' kills=' + r.kills : ''}`);
    await new Promise((r) => setTimeout(r, 500));
  }
  console.error(`no win in ${ATTEMPTS} attempts`); process.exit(2);
})();
