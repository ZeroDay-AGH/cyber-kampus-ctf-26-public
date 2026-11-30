// Free-roam phase for AmongSus, built on the Skeld map engine (skeld.js).
// You are the Impostor; three crewmate bots wander the ship. Walk up to one and
// press E / Space (or the Kill button) to eliminate them, which calls the
// emergency meeting. Bots are client-side eye-candy; the authoritative
// kill / meeting state lives on the server (/api/game/:id/kill).
import SkeldGame, { COLORS, loadLayout } from '/static/skeld.js';

const GAME_ID = location.pathname.split('/')[2];
const BOT_SPEED = 430; // same as the player
const $ = id => document.getElementById(id);
const canvas = $('map'), hudRoom = $('hudRoom'), fade = $('fade');
const killBtn = $('killBtn'), ventBtn = $('ventBtn'), mapBtn = $('mapBtn');

let game;
const bots = new Map(); // id -> {path, wait}

// ---- bot AI: walk the real collision grid between stations ----------------
const NODE = 4; // BFS node = 4 collision cells
function findPath(g, from, to) {
  const { cell, w, h } = g.col;
  const step = cell * NODE;
  const nw = Math.ceil(w * cell / step), nh = Math.ceil(h * cell / step);
  const ok = (cx, cy) => cx >= 0 && cy >= 0 && cx < nw && cy < nh &&
    g.walkable(cx * step + step / 2, cy * step + step / 2);
  const key = (x, y) => y * nw + x;
  const snap = (p) => {
    const cx = Math.floor(p[0] / step), cy = Math.floor(p[1] / step);
    for (let r = 0; r < 6; r++) for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++)
      if (ok(cx + dx, cy + dy)) return [cx + dx, cy + dy];
    return null;
  };
  const a = snap(from), b = snap(to);
  if (!a || !b) return null;
  const prev = new Map([[key(...a), -1]]);
  const q = [a];
  for (let i = 0; i < q.length; i++) {
    const [x, y] = q[i];
    if (x === b[0] && y === b[1]) break;
    for (const [dx, dy] of [[1,0],[-1,0],[0,1],[0,-1]]) {
      const nx = x + dx, ny = y + dy;
      if (!ok(nx, ny) || prev.has(key(nx, ny))) continue;
      prev.set(key(nx, ny), key(x, y));
      q.push([nx, ny]);
    }
  }
  if (!prev.has(key(...b))) return null;
  const path = [];
  for (let k = key(...b); k !== -1; k = prev.get(k))
    path.push([(k % nw) * step + step / 2, Math.floor(k / nw) * step + step / 2]);
  return path.reverse();
}

function pickDestination(id) {
  const st = Object.values(game.layout.stations);
  const dest = st[Math.floor(Math.random() * st.length)].pos;
  const p = game.peers.get(id);
  const path = findPath(game, [p.x, p.y], dest);
  bots.get(id).path = path ? path.concat([dest]) : [];
  bots.get(id).wait = 0.5 + Math.random() * 2.5;
}

function tickBots(dt) {
  for (const [id, ai] of bots) {
    const p = game.peers.get(id);
    if (!p) continue;
    if (!ai.path || !ai.path.length) {
      p.m = 0; p.t = 0;
      ai.wait = (ai.wait ?? 0) - dt;
      if (ai.wait <= 0) pickDestination(id);
      continue;
    }
    const [tx, ty] = ai.path[0];
    const dx = tx - p.x, dy = ty - p.y, d = Math.hypot(dx, dy);
    const s = BOT_SPEED * dt;
    if (d <= s) { p.x = tx; p.y = ty; ai.path.shift(); }
    else { p.x += dx / d * s; p.y += dy / d * s; }
    if (Math.abs(dx) > 1) p.d = dx > 0 ? 1 : -1;
    p.tx = p.x; p.ty = p.y; p.m = 1;
    p.t += dt;
  }
}

// ---- kill -> body -> report -> meeting ----------------------------------------
// The kill does NOT start the meeting. A surviving crewmate who comes near the
// body reports it (any of them — whoever roams close first; the nearest one is
// also dispatched to walk over so the body is always found eventually). The
// server also forces the meeting 25s after the kill. Kill cooldown is 30s
// (> 25s), so a second kill can never happen. The server enforces the
// authoritative state; this file is presentation only.
const COOLDOWN_S = 30;
const REACT_MS = 4000;
const REPORT_RADIUS = 130;
let killedAt = 0, body = null, reporter = null, meeting = false, reported = false;

function placeBody(info) {
  body = info;
  game.peers.set(info.id, { name: info.name, color: info.color, x: info.x, y: info.y,
    tx: info.x, ty: info.y, d: 1, s: 0, m: 0, t: 0, dead: true });
  bots.delete(info.id);
  // the closest surviving crewmate notices the body a few seconds later and goes to report it
  let best = null, bd = Infinity;
  for (const id of bots.keys()) {
    const q = game.peers.get(id);
    const d = Math.hypot(q.x - info.x, q.y - info.y);
    if (d < bd) { bd = d; best = id; }
  }
  if (best) {
    const delay = Math.max(0, REACT_MS + Math.random() * 2500 - (info.ago || 0));
    setTimeout(() => {
      const q = game.peers.get(best);
      if (!q || meeting) return;
      const path = findPath(game, [q.x, q.y], [info.x, info.y]);
      bots.get(best).path = (path || []).concat([[info.x, info.y]]);
      bots.get(best).wait = 0;
      reporter = best;
    }, delay);
  }
}

async function doKill(target) {
  if (killedAt || meeting || !target) return;
  killedAt = Date.now();
  let ok = false;
  try {
    const r = await fetch('/api/game/' + GAME_ID + '/kill', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ target: target.id, x: target.x, y: target.y })
    });
    ok = r.ok;
  } catch (e) {}
  if (!ok) { killedAt = 0; return; }
  placeBody({ id: target.id, name: target.name, color: target.color, x: Math.round(target.x), y: Math.round(target.y) });
}

function startMeetingFade() {
  if (meeting) return;
  meeting = true;
  game.paused = true;
  fade.classList.add('on');
  setTimeout(() => { location.href = '/game/' + GAME_ID + '/vote'; }, 1300);
}

function tickReport() {
  if (meeting || reported || !body) return;
  // Any surviving crewmate who comes near the body reports it — not just the one
  // dispatched to walk over (that dispatch, in placeBody, only guarantees the
  // body is eventually found; a bot that happens to roam past it reports sooner).
  for (const id of bots.keys()) {
    const p = game.peers.get(id);
    if (p && Math.hypot(p.x - body.x, p.y - body.y) < REPORT_RADIUS) {
      reported = true; reporter = null;
      fetch('/api/game/' + GAME_ID + '/report', { method: 'POST' }).catch(() => {});
      return;
    }
  }
}

async function poll() {
  try {
    const st = await (await fetch('/api/game/' + GAME_ID + '/state')).json();
    if (st.tasks != null) $('taskFill').style.width = (st.tasks * 100).toFixed(1) + '%';
    if (st.phase === 'meeting' || st.phase === 'ended') startMeetingFade();
  } catch (e) {}
}

function toggleFs() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => {});
}

// ---- boot -------------------------------------------------------------------
(async function boot() {
  const st = await (await fetch('/api/game/' + GAME_ID + '/state')).json();
  if (!st || !st.players) { location.href = '/lobby'; return; }
  if (st.phase === 'meeting' || st.phase === 'ended') { location.href = '/game/' + GAME_ID + '/vote'; return; }
  const layout = await loadLayout();
  const meP = st.players.find(p => p.id === st.you);
  game = new SkeldGame(canvas, {
    layout, color: meP.color, name: meP.name, hat: meP.hat,
    onKill: doKill,
    onUse: () => {},
    onHud: h => {
      hudRoom.textContent = h.room || '';
      killBtn.disabled = !h.useTarget || !!killedAt || meeting;
      ventBtn.disabled = !h.ventAvailable;
    },
  });
  // every vent network is open to the Impostor
  game.setUnlockedNetworks(new Set(Object.keys(layout.networks)));
  await game.load();

  // spawn the bots at random stations, spread out
  const stations = Object.values(layout.stations).map(s => s.pos).sort(() => Math.random() - 0.5);
  for (const p of st.players) {
    if (p.id === st.you || p.role !== 'crew') continue;
    const [x, y] = stations.pop();
    game.peers.set(p.id, { name: p.name, color: p.color, x, y, tx: x, ty: y, d: 1, s: 0, m: 0, t: 0 });
    bots.set(p.id, { path: [], wait: Math.random() * 2 });
  }

  if (st.body) {
    killedAt = Date.now() - st.body.ago;
    placeBody({ ...st.body });
  }

  let last = performance.now();
  (function loop(now) {
    tickBots(Math.min(0.05, (now - last) / 1000)); last = now;
    tickReport();
    requestAnimationFrame(loop);
  })(last);
  setInterval(() => { if (document.hidden) { tickBots(0.1); tickReport(); } }, 100);
  setInterval(poll, 500);
  setInterval(() => {
    const cd = $('killCd');
    if (!killedAt || meeting) { cd.textContent = ''; return; }
    const left = Math.max(0, Math.ceil(COOLDOWN_S - (Date.now() - killedAt) / 1000));
    cd.textContent = left || '';
  }, 250);
  $('fsBtn').addEventListener('click', () => { $('fsBtn').blur(); toggleFs(); });
  addEventListener('keydown', e => { if (e.key.toLowerCase() === 'f' && !e.repeat) toggleFs(); });

  killBtn.addEventListener('click', () => { killBtn.blur(); game.use(); });
  ventBtn.addEventListener('click', () => { ventBtn.blur(); game.ventAction(); });
  mapBtn.addEventListener('click', () => { mapBtn.blur(); game.toggleMap(); });
  canvas.focus();
})().catch(e => console.error('play: failed', e));
