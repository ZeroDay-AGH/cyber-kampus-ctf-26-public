'use strict';

const express = require('express');
const multer = require('multer');
const cookieParser = require('cookie-parser');
const crypto = require('crypto');
const path = require('path');
const fs = require('fs');

const PORT = process.env.PORT || 3000;
const ORIGIN = process.env.ORIGIN || `http://127.0.0.1:${PORT}`;
const FLAG = (process.env.FLAG || readFlag() || 'ckctf{fake_flag_for_local_testing}').trim();

function readFlag() {
  try { return fs.readFileSync(path.join(__dirname, 'flag.txt'), 'utf8'); } catch { return null; }
}

const UPLOAD_DIR = path.join(__dirname, 'data', 'uploads');
fs.mkdirSync(UPLOAD_DIR, { recursive: true });

// ---------------------------------------------------------------- state
const users = new Map();     // id -> {id, name, pass, pfp:{name,file,type}}
const sessions = new Map();  // token -> userId
const csrfTokens = new Map();// sid token -> csrf token
const avatarByName = new Map(); // profile-picture filename -> userId (asset index)
const games = new Map();     // id -> game
const botPool = [];          // reusable crewmate bot users (see acquireBots)
let uid = 0, gid = 0;

const CREW_COLORS = ['red', 'blue', 'green', 'cyan', 'orange', 'pink', 'yellow', 'purple'];

// In-game crewmate drawn with plain HTML/CSS (see .crewmate in style.css).
// Color is whitelisted, never user-controlled markup.
function hatUrl(u) { return u && u.hat ? `/u/${u.id}/hat?v=${u.hat.file}` : null; }
function crewmateHtml(color, hat) {
  const c = CREW_COLORS.includes(color) ? color : 'red';
  const hatTag = hat ? `<img class="hat" src="${escapeHtml(hat)}" alt="">` : '';
  return `<div class="crewmate crew-${c}" role="img" aria-label="${c} crewmate">
    <div class="cm-fig">
      ${hatTag}
      <div class="body">
        <div class="body-light-part"></div>
        <div class="face">
          <div class="face-light-part">
            <div class="shimmer"></div>
          </div>
        </div>
        <div class="backpack">
          <div class="backpack-light-part"></div>
        </div>
        <div class="leg-left"></div>
        <div class="leg-right-under"></div>
        <div class="leg-right"></div>
      </div>
    </div>
  </div>`;
}

function newUser(name, pass, bot = false) {
  const id = 'u' + (++uid);
  // color = the player's in-game crewmate (fixed art); pfp = uploaded profile picture
  // Every player gets a default profile-picture filename (= their id) so the
  // voting screen always has an /assets/players/<name> to point an <img> at.
  const u = { id, name, pass, bot, color: null, pfp: { name: id, file: null, type: null }, hat: null };
  users.set(id, u);
  avatarByName.set(id, id);
  return u;
}
// Point a profile-picture filename at a user (replacing any previous one).
function setAvatarName(u, name) {
  if (u.pfp && u.pfp.name && avatarByName.get(u.pfp.name) === u.id) avatarByName.delete(u.pfp.name);
  u.pfp.name = name;
  avatarByName.set(name, u.id);
}
function escapeHtml(s) {
  return String(s).replace(/[&<>"'/]/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '/': '&#47;' }[c]
  ));
}
function auth(req) {
  const t = req.cookies.sid;
  if (t && sessions.has(t)) return users.get(sessions.get(t));
  return null;
}

// ---------------------------------------------------------------- app
const app = express();
app.use(cookieParser());
app.use(express.json());
app.use(express.urlencoded({ extended: false }));

// Two CSPs, applied consistently everywhere:
//   PAGE_CSP  — every HTML page / API response: strict, no inline/eval => no XSS.
//   ASSET_CSP — every user-servable asset (crew art + hats under /u/*, uploaded
//               profile pictures under /assets/*): fully inert, so a served file
//               can never behave as an active document.
const PAGE_CSP =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; " +
  "img-src 'self' data:; object-src 'self'; frame-src 'self'; " +
  "base-uri 'none'; form-action 'self'";
const ASSET_CSP = "sandbox; default-src 'none'";
// Inert headers for every asset route (consistent across crew art, hats, pfps).
function inertAsset(res) {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Content-Security-Policy', ASSET_CSP);
}
app.use((req, res, next) => {
  // Asset routes set their own (inert) CSP below; everything else is a page.
  if (req.path.startsWith('/u/') || req.path.startsWith('/assets/')) return next();
  res.setHeader('Content-Security-Policy', PAGE_CSP);
  res.setHeader('X-Frame-Options', 'SAMEORIGIN');
  next();
});

app.use('/static', express.static(path.join(__dirname, 'public')));

// -------- avatar upload (the asset store)
const upload = multer({
  storage: multer.diskStorage({
    destination: UPLOAD_DIR,
    filename: (req, file, cb) => cb(null, crypto.randomBytes(12).toString('hex')),
  }),
  limits: { fileSize: 256 * 1024 },
  // keep the FULL submitted filename (incl. any path) in file.originalname,
  // instead of multer's default basename-only. The avatar is published under it.
  preservePath: true,
});

const ALLOWED = { 'image/png': 'png', 'image/svg+xml': 'svg', 'image/jpeg': 'jpg' };

// Upload your PROFILE PICTURE. Two things are player-controlled:
//   - the image bytes (shown via <img>, so they can't run script), and
//   - the uploaded file's own filename, which is the name the picture is
//     published under at /assets/players/<name>.
// The filename is taken verbatim from the upload's Content-Disposition
// (file.originalname, full path preserved — see preservePath above; only its
// length is bounded) and later dropped into an <img src=...> on the voting screen.
app.post('/api/pfp', upload.single('pfp'), (req, res) => {
  const u = auth(req);
  if (!u) { if (req.file) fs.unlinkSync(req.file.path); return res.status(401).json({ error: 'Log in first' }); }
  if (!req.file) return res.status(400).json({ error: 'No file' });
  const type = req.file.mimetype;
  if (!ALLOWED[type]) { fs.unlinkSync(req.file.path); return res.status(400).json({ error: 'Use a PNG, JPG or SVG image' }); }
  if (u.pfp && u.pfp.file) { try { fs.unlinkSync(path.join(UPLOAD_DIR, u.pfp.file)); } catch {} }
  u.pfp.file = req.file.filename;
  u.pfp.type = type;
  const name = String(req.file.originalname || '').slice(0, 200) || u.id;
  setAvatarName(u, name);
  res.json({ ok: true, name });
});

// Optional hat: a plain raster image shown on top of the crewmate. The type is
// taken from the file's magic bytes (never the client's claim) and the asset
// is served inert, so a hat can't carry markup.
const HAT_TYPES = [
  ['image/png', b => b.length > 8 && b.readUInt32BE(0) === 0x89504e47],
  ['image/jpeg', b => b.length > 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff],
  ['image/gif', b => b.length > 6 && b.toString('latin1', 0, 4) === 'GIF8'],
  ['image/webp', b => b.length > 12 && b.toString('latin1', 0, 4) === 'RIFF' && b.toString('latin1', 8, 12) === 'WEBP'],
];
function dropHat(u) {
  if (u.hat) { try { fs.unlinkSync(path.join(UPLOAD_DIR, u.hat.file)); } catch {} }
  u.hat = null;
}
app.post('/api/hat', upload.single('hat'), (req, res) => {
  const u = auth(req);
  if (!u) { if (req.file) fs.unlinkSync(req.file.path); return res.status(401).json({ error: 'Log in first' }); }
  if (!req.file) return res.status(400).json({ error: 'No file' });
  const head = fs.readFileSync(req.file.path).subarray(0, 16);
  const hit = HAT_TYPES.find(([, test]) => test(head));
  if (!hit) { fs.unlinkSync(req.file.path); return res.status(400).json({ error: 'Use a PNG, JPG, GIF or WebP image' }); }
  dropHat(u);
  u.hat = { file: req.file.filename, type: hit[0] };
  res.json({ ok: true });
});
app.delete('/api/hat', (req, res) => {
  const u = auth(req);
  if (!u) return res.status(401).json({ error: 'Log in first' });
  dropHat(u);
  res.json({ ok: true });
});
app.get('/u/:id/hat', (req, res) => {
  const u = users.get(req.params.id);
  if (!u || !u.hat) return res.status(404).end();
  inertAsset(res);
  res.type(u.hat.type);
  res.sendFile(path.join(UPLOAD_DIR, u.hat.file));
});

app.post('/api/password', (req, res) => {
  const u = auth(req);
  if (!u) return res.status(401).json({ error: 'Log in first' });
  const { current, password } = req.body;
  if (String(current || '') !== u.pass) return res.status(403).json({ error: 'Current password is wrong' });
  if (!password || String(password).length > 72) return res.status(400).json({ error: 'Pick a new password' });
  u.pass = String(password);
  res.json({ ok: true });
});

app.post('/api/logout', (req, res) => {
  sessions.delete(req.cookies.sid);
  res.clearCookie('sid');
  res.json({ ok: true });
});

// Pick your in-game crewmate color (whitelisted — never user markup).
app.post('/api/color', (req, res) => {
  const u = auth(req);
  if (!u) return res.status(401).json({ error: 'Log in first' });
  const c = String(req.body.color || '');
  if (!CREW_COLORS.includes(c)) return res.status(400).json({ error: 'bad color' });
  u.color = c;
  res.json({ ok: true });
});

// -------- in-game crewmate avatar: FIXED art chosen by the player's color.
// Always one of our own SVGs, meant to be shown via <img>. Not user content.
app.get('/u/:id/avatar', (req, res) => {
  const u = users.get(req.params.id);
  const color = (u && u.color) || defaultColor(req.params.id);
  inertAsset(res);
  res.type('image/svg+xml');
  res.sendFile(path.join(__dirname, 'public', `crew-${color}.svg`));
});

// -------- uploaded PROFILE PICTURE, published under a player-chosen filename.
// Served inert (sandbox CSP + nosniff) and only ever shown via <img>, so the
// bytes themselves can't run script. The *filename* in the path is the whole
// game: the voting screen builds <img src="/assets/players/<name>"> from it.
app.get('/assets/players/:name', (req, res) => {
  inertAsset(res);
  const owner = avatarByName.get(req.params.name);
  const u = owner && users.get(owner);
  if (!u || !u.pfp || !u.pfp.file) {
    res.type('image/svg+xml');
    return res.sendFile(path.join(__dirname, 'public', 'pfp-default.svg'));
  }
  res.type(u.pfp.type);
  res.sendFile(path.join(UPLOAD_DIR, u.pfp.file));
});

function defaultColor(id) {
  let h = 0; for (const c of id) h = (h * 31 + c.charCodeAt(0)) & 255;
  return CREW_COLORS[h % CREW_COLORS.length];
}

// -------- auth
app.post('/api/register', (req, res) => {
  const { username, password } = req.body;
  if (!username || !password) return res.status(400).json({ error: 'Enter a username and password' });
  if ([...users.values()].some(u => u.name === username))
    return res.status(409).json({ error: 'That name is taken' });
  const u = newUser(String(username).slice(0, 24), String(password));
  login(res, u);
  res.json({ ok: true, id: u.id });
});

app.post('/api/login', (req, res) => {
  const { username, password } = req.body;
  const u = [...users.values()].find(x => x.name === username && x.pass === password);
  if (!u) return res.status(401).json({ error: 'Wrong username or password' });
  login(res, u);
  res.json({ ok: true, id: u.id });
});

function login(res, u) {
  const t = crypto.randomBytes(24).toString('hex');
  sessions.set(t, u.id);
  res.cookie('sid', t, { httpOnly: true, sameSite: 'Lax' });
  // Anti-CSRF token for state-changing requests. Readable by our own JS so the
  // SPA can echo it back in the X-CSRF-Token header.
  const csrf = crypto.randomBytes(16).toString('hex');
  csrfTokens.set(t, csrf);
  res.cookie('csrf', csrf, { httpOnly: false, sameSite: 'Lax' });
}

// -------- game
function publicPlayer(g, pid) {
  const p = g.players[pid];
  const u = users.get(pid);
  return { id: pid, name: u.name, role: p.role, color: u.color || defaultColor(pid), hat: hatUrl(u),
    voted: !!p.vote, ejected: p.ejected, dead: !!p.dead };
}
function gameState(g, viewer) {
  return {
    id: g.id,
    phase: g.phase,
    you: g.players[viewer] ? viewer : null,
    youAre: g.players[viewer] ? g.players[viewer].role : null,
    // dead crewmates leave the round: they don't appear in the meeting and
    // can't be voted for. The play screen tracks bodies on its own.
    players: Object.keys(g.players).filter(pid => !g.players[pid].dead).map(pid => publicPlayer(g, pid)),
    tasks: g.phase === 'play' ? Math.min(1, (Date.now() - g.taskStart) / g.taskTotal) : null,
    body: g.body ? { ...g.body, ago: Date.now() - g.body.at } : null,
    result: g.result,
    flag: g.result === 'impostor' && g.players[viewer] && g.players[viewer].role === 'impostor' ? FLAG : undefined,
  };
}

app.post('/api/game/new', async (req, res) => {
  const u = auth(req);
  if (!u) return res.status(401).json({ error: 'Log in first' });

  const id = 'g' + (++gid);
  // The round starts in the free-roam PLAY phase: you (the Impostor) and three
  // crewmate bots wander the ship. The meeting only begins once you eliminate
  // a crewmate (see /api/game/:id/kill).
  const g = { id, phase: 'play', players: {}, bots: [], chat: [], result: null, created: Date.now() };

  // hand out distinct in-game colors: you keep whatever color you customized
  // (default red), bots get the rest.
  const taken = new Set([u.color || 'red']);
  const palette = CREW_COLORS.filter(c => !taken.has(c)).sort(() => Math.random() - 0.5);
  if (!u.color) u.color = 'red';
  g.players[u.id] = { role: 'impostor', vote: null, ejected: false, dead: false };

  // three crewmate bots: reuse idle ones from the pool (minting new only when
  // every bot is already busy in another live game), re-skinning them for this
  // round. They're returned to the pool when the round ends.
  const names = pickBotNames();
  acquireBots(3).forEach((b, i) => {
    b.name = names[i];
    b.color = palette.pop();
    g.players[b.id] = { role: 'crew', vote: null, ejected: false, dead: false };
    g.bots.push({ user: b, token: b.token });
  });
  // Task bar: fills over a random 100-120s. If it fills while the round is still
  // in free-roam, the crew wins and the round ends.
  g.taskTotal = 100000 + Math.floor(Math.random() * 20001);
  g.taskStart = Date.now();
  g.taskTimer = setTimeout(() => {
    if (g.phase !== 'play') return;
    g.phase = 'ended';
    g.result = 'tasks';
    g.chat.push({ from: 'SYSTEM', text: 'The crew finished their tasks.' });
    releaseBots(g);
  }, g.taskTotal);
  games.set(id, g);

  res.json({ ok: true, game: id });
});

let botNamePool = ['Blue', 'Green', 'Cyan', 'Lime', 'Orange', 'Pink', 'Purple', 'Yellow'];
function pickBotNames() {
  const a = [...botNamePool].sort(() => Math.random() - 0.5).slice(0, 3);
  return a.map(n => n + '_' + crypto.randomBytes(2).toString('hex'));
}

// Borrow `n` idle crewmate bots. Reuse pooled bots that aren't currently busy in
// a live game; only mint a brand-new bot user when they're all taken (i.e. under
// concurrent games). Reused bots keep their id + session token, so the user and
// session tables stay bounded instead of growing by three every single game.
function acquireBots(n) {
  const out = [];
  for (const b of botPool) {
    if (out.length >= n) break;
    if (!b.busy) { b.busy = true; out.push(b); }
  }
  while (out.length < n) {
    const b = newUser('crew', crypto.randomBytes(8).toString('hex'), true);
    b.token = crypto.randomBytes(24).toString('hex');
    sessions.set(b.token, b.id);
    b.busy = true;
    botPool.push(b);
    out.push(b);
  }
  return out;
}
// Return a finished round's bots to the pool for the next game to reuse.
function releaseBots(g) {
  for (const b of g.bots) if (b.user) b.user.busy = false;
}

// Eliminate a crewmate on the map. Only the Impostor can do this, only during
// the play phase, and only ONCE per round: the kill cooldown (30s) is longer
// than the fixed 25s fuse after which the meeting is forced, so a second kill
// is impossible. The meeting is NOT started here: a surviving crewmate has to
// walk to the body and report it (/report), or the 25s fuse fires.
const KILL_COOLDOWN_MS = 30000;
const MEETING_FUSE_MS = 25000;
const MEETING_RESOLVE_MS = 15000; // safety net: resolve a meeting even if a bot stalls

app.post('/api/game/:id/kill', (req, res) => {
  const u = auth(req);
  const g = games.get(req.params.id);
  if (!u || !g || !g.players[u.id]) return res.status(403).json({ error: 'not in game' });
  if (g.players[u.id].role !== 'impostor') return res.status(403).json({ error: 'only the impostor can kill' });
  if (g.phase !== 'play') return res.status(400).json({ error: 'round not in play phase' });
  if (g.body || (g.killCooldownUntil && Date.now() < g.killCooldownUntil))
    return res.status(429).json({ error: 'kill on cooldown' });
  const target = String(req.body.target || '');
  const t = g.players[target];
  if (!t || t.role !== 'crew' || t.dead) return res.status(400).json({ error: 'invalid target' });
  const num = v => (Number.isFinite(Number(v)) ? Math.round(Number(v)) : 0);

  t.dead = true;
  const tu = users.get(target);
  g.body = { id: target, name: tu.name, color: tu.color, x: num(req.body.x), y: num(req.body.y), at: Date.now() };
  g.killCooldownUntil = g.body.at + KILL_COOLDOWN_MS;
  g.chat.push({ from: 'SYSTEM', text: `${tu.name} was found dead.` });

  // Fuse: whether or not anyone reaches the body, the meeting starts 25s after the kill.
  g.fuse = setTimeout(() => startMeeting(g), MEETING_FUSE_MS);
  res.json({ ok: true, cooldownMs: KILL_COOLDOWN_MS });
});

// A surviving crewmate reached the body and reports it. Only valid once a
// body exists; there is no way to reach the meeting without a kill.
app.post('/api/game/:id/report', (req, res) => {
  const u = auth(req);
  const g = games.get(req.params.id);
  if (!u || !g || !g.players[u.id]) return res.status(403).json({ error: 'not in game' });
  if (g.phase !== 'play' || !g.body) return res.status(400).json({ error: 'nothing to report' });
  startMeeting(g);
  res.json({ ok: true });
});

// Transition from the play phase into the emergency meeting: launch the
// surviving crew bots (they open the voting screen in real headless browsers)
// and arm the safety-net resolve timer.
function startMeeting(g) {
  if (g.phase !== 'play') return;
  g.phase = 'meeting';
  if (g.fuse) clearTimeout(g.fuse);
  g.chat.push({ from: 'SYSTEM', text: 'Meeting called.' });

  const impostorId = Object.keys(g.players).find(pid => g.players[pid].role === 'impostor');
  const livingBots = g.bots.filter(b => !g.players[b.user.id].dead);
  require('./bot').runMeeting(g, livingBots, ORIGIN).catch(e => console.error('bot error', e));

  // Safety net: resolve even if a bot stalls — but first apply the crew's
  // DEFAULT behaviour (side against the impostor) for any living crewmate that
  // hasn't voted yet. A vote already cast (including one hijacked via the CSRF)
  // is left untouched by the `!p.vote` guard, so this only fills in bots that
  // never got to vote. Without it, an overloaded/stalled bot would let the
  // meeting resolve on the attacker's single vote alone — an unearned win that
  // needs no exploit, just enough concurrent load to slow the headless bots.
  g.timer = setTimeout(() => {
    if (g.phase !== 'meeting') return;
    for (const [pid, p] of Object.entries(g.players)) {
      if (p.role === 'crew' && !p.dead && !p.vote && pid !== impostorId) p.vote = impostorId;
    }
    resolveMeeting(g);
  }, MEETING_RESOLVE_MS);
}

app.get('/api/game/:id/state', (req, res) => {
  const u = auth(req);
  const g = games.get(req.params.id);
  if (!g) return res.status(404).json({ error: 'no game' });
  res.json(gameState(g, u ? u.id : null));
});

app.get('/api/game/:id/chat', (req, res) => {
  const g = games.get(req.params.id);
  if (!g) return res.status(404).json({ error: 'no game' });
  res.json({ chat: g.chat });
});

app.post('/api/game/:id/chat', (req, res) => {
  const u = auth(req);
  const g = games.get(req.params.id);
  if (!u || !g || !g.players[u.id]) return res.status(403).json({ error: 'not in game' });
  const text = String(req.body.text || '').slice(0, 300);
  g.chat.push({ from: u.name, text });
  res.json({ ok: true });
});

// The vote endpoint carries anti-CSRF protection... but the check only verifies
// that *a* token is present, never that it matches the caller's session. It also
// honours GET as well as POST (a "convenience" that turns any same-origin <img>
// or link pointing at it into a working cross-request vote).
function csrfPresent(req) {
  const token = req.get('x-csrf-token') || req.query.csrf || (req.body && req.body.csrf);
  // TODO(security): compare against csrfTokens.get(req.cookies.sid). For now we
  // just require the client to have sent *something* — the SPA always does.
  return token != null && String(token).length > 0;
}

function castVote(req, res) {
  const u = auth(req);
  const g = games.get(req.params.id);
  if (!u || !g || !g.players[u.id]) return res.status(403).json({ error: 'not in game' });
  if (!csrfPresent(req)) return res.status(403).json({ error: 'missing CSRF token' });
  if (g.phase !== 'meeting') return res.status(400).json({ error: 'voting closed' });
  const me = g.players[u.id];
  if (me.vote) return res.status(400).json({ error: 'already voted' });
  const target = String((req.body && req.body.target) || req.query.target || '');
  if (target === u.id) return res.status(400).json({ error: 'cannot vote yourself' });
  if (!g.players[target] || g.players[target].dead) return res.status(400).json({ error: 'no such player' });
  me.vote = target;
  g.chat.push({ from: 'SYSTEM', text: `${users.get(u.id).name} voted.` });
  if (Object.values(g.players).filter(p => !p.dead).every(p => p.vote)) resolveMeeting(g);
  res.json({ ok: true });
}
app.post('/api/game/:id/vote', castVote);
app.get('/api/game/:id/vote', castVote);

function resolveMeeting(g) {
  if (g.phase !== 'meeting') return;
  g.phase = 'ended';
  if (g.timer) clearTimeout(g.timer);
  if (g.taskTimer) clearTimeout(g.taskTimer);
  releaseBots(g);
  const tally = {};
  for (const [pid, p] of Object.entries(g.players))
    if (p.vote) tally[p.vote] = (tally[p.vote] || 0) + 1;
  let ejected = null, top = 0, tie = false;
  for (const [pid, n] of Object.entries(tally)) {
    if (n > top) { top = n; ejected = pid; tie = false; }
    else if (n === top) tie = true;
  }
  if (tie || !ejected) {
    g.result = 'skipped';
    g.chat.push({ from: 'SYSTEM', text: 'Tie. Nobody was ejected.' });
    return;
  }
  g.players[ejected].ejected = true;
  const ejRole = g.players[ejected].role;
  g.chat.push({ from: 'SYSTEM', text: `${users.get(ejected).name} was ejected.` });
  const impostors = Object.values(g.players).filter(p => p.role === 'impostor' && !p.ejected && !p.dead).length;
  const crew = Object.values(g.players).filter(p => p.role === 'crew' && !p.ejected && !p.dead).length;
  if (impostors === 0) { g.result = 'crew'; g.chat.push({ from: 'SYSTEM', text: 'The Impostor was ejected.' }); }
  else if (impostors >= crew) { g.result = 'impostor'; g.chat.push({ from: 'SYSTEM', text: 'A crewmate was ejected.' }); }
  else { g.result = 'ongoing'; g.chat.push({ from: 'SYSTEM', text: 'A crewmate was ejected.' }); }
}

// ---------------------------------------------------------------- pages
app.get('/', (req, res) => {
  const u = auth(req);
  if (!u) {
    return res.type('html').send(page('AmongSus', `
      <main class="authcard">
        <h1>AmongSus</h1>
        <form id="auth">
          <input name="username" placeholder="Username" autocomplete="username" required>
          <input name="password" type="password" placeholder="Password" autocomplete="current-password" required>
          <div class="msg" id="msg"></div>
          <button class="btn primary">Log in</button>
          <button class="btn" type="button" id="register">Register</button>
        </form>
      </main>
    `, '/static/home.js'));
  }
  const color = u.color || defaultColor(u.id);
  const swatches = CREW_COLORS.map(c =>
    `<button type="button" class="swatch crew-${c}${c === color ? ' sel' : ''}" data-color="${c}" title="${c}" aria-label="${c}"></button>`
  ).join('');
  res.type('html').send(page('AmongSus', `
    <nav class="top"><a href="/profile">Profile</a><button class="link" id="logout">Log out</button></nav>
    <main class="home">
      <div class="stand" id="stand">${crewmateHtml(color, hatUrl(u))}</div>
      <div class="uname">${escapeHtml(u.name)}</div>
      <div class="swatches">${swatches}</div>
      <div class="hatrow">
        <label class="btn small">${u.hat ? 'Change hat' : 'Add hat'}
          <input type="file" id="hatFile" accept="image/png,image/jpeg,image/gif,image/webp" hidden></label>
        ${u.hat ? '<button class="btn small" id="hatClear">Remove</button>' : ''}
      </div>
      <div class="msg" id="msg"></div>
      <button class="btn primary big" id="play">Play</button>
    </main>
  `, '/static/home.js'));
});

app.get('/lobby', (req, res) => res.redirect('/'));
app.get('/login', (req, res) => res.redirect('/'));

app.get('/profile', (req, res) => {
  const u = auth(req);
  if (!u) return res.redirect('/');
  res.type('html').send(page('Profile', `
    <nav class="top"><a href="/">&larr; Back</a></nav>
    <main class="profile">
      <h1>${escapeHtml(u.name)}</h1>
      <section>
        <h3>Profile picture</h3>
        <img class="pfp" src="/assets/players/${escapeHtml((u.pfp && u.pfp.name) || u.id)}" alt="">
        <form id="pfpForm">
          <input type="file" name="pfp" accept="image/*" required>
          <button class="btn">Upload</button>
        </form>
        <div class="msg" id="pfpMsg"></div>
      </section>
      <section>
        <h3>Password</h3>
        <form id="pwForm">
          <input name="current" type="password" placeholder="Current password" autocomplete="current-password" required>
          <input name="password" type="password" placeholder="New password" autocomplete="new-password" required>
          <button class="btn">Change</button>
        </form>
        <div class="msg" id="pwMsg"></div>
      </section>
    </main>
  `, '/static/profile.js'));
});

// the free-roam PLAY screen: a top-down view of the ship. You (the Impostor)
// and three crewmate bots wander the rooms. Walk up to a crewmate and eliminate
// them to trigger the emergency meeting. The whole map is rendered client-side
// (public/play.js); the server only holds the roster and the kill/meeting state.
app.get('/game/:id/play', (req, res) => {
  const g = games.get(req.params.id);
  if (!g) return res.status(404).type('html').send(page('404', '<h1>No such game</h1>'));
  const viewer = auth(req);
  if (!viewer || !g.players[viewer.id]) return res.redirect('/');
  res.type('html').send(page('AmongSus', `
    <div class="play" id="play">
      <div class="taskbar"><div class="fill" id="taskFill"></div><span>Tasks</span></div>
      <button class="ico fs" id="fsBtn" title="Fullscreen (F)" aria-label="Fullscreen">
        <svg viewBox="0 0 24 24"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg></button>
      <div class="actions">
        <button class="act" id="mapBtn" title="Map (M)">
          <svg viewBox="0 0 24 24"><path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2zM9 4v14M15 6v14"/></svg><b>Map</b></button>
        <button class="act" id="ventBtn" title="Vent (V)" disabled>
          <svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M6 9h12M6 12h12M6 15h12"/></svg><b>Vent</b></button>
        <button class="act kill" id="killBtn" title="Kill (E / Space)" disabled>
          <svg viewBox="0 0 24 24"><path d="M14.5 3.5L20.5 3.5 20.5 9.5 9 21 3 15zM8 12l4 4"/></svg><b>Kill</b><i class="cd" id="killCd"></i></button>
      </div>
      <div class="stage" id="stage">
        <canvas id="map" tabindex="0"></canvas>
        <div class="roomname" id="hudRoom"></div>
        <div class="fade" id="fade"></div>
      </div>
    </div>
  `, '/static/play.js', null, true));
});

// the emergency-meeting / voting screen.
// Each seat shows the player's fixed in-game crewmate (<img>, safe) with their
// uploaded PROFILE PICTURE pinned on as a badge via <object> — the live
// same-origin document that makes the stored XSS possible.
app.get('/game/:id/vote', (req, res) => {
  const g = games.get(req.params.id);
  if (!g) return res.status(404).type('html').send(page('404', '<h1>No such game</h1>'));
  const viewer = auth(req);
  const plates = Object.keys(g.players).filter(pid => !g.players[pid].dead).map(pid => {
    const p = users.get(pid);
    const you = viewer && viewer.id === pid ? '<span class="tagyou">you</span>' : '';
    // The profile-picture badge is a plain <img>. Its URL is built from the
    // player's own profile-picture *filename*, which is placed into the src
    // without any path checking — see /assets/players and /api/pfp.
    const pfpName = (p.pfp && p.pfp.name) || pid;
    return `<div class="plate" data-pid="${pid}">
      <div class="pic">
        <div class="cm">${crewmateHtml(p.color || defaultColor(pid), hatUrl(p))}</div>
        <img class="pfpbadge" src="/assets/players/${escapeHtml(pfpName)}" alt="">
      </div>
      <div class="pname"><span class="nm">${escapeHtml(p.name)}</span>${you}</div>
      <span class="chk" title="Voted"></span>
      <button class="btn vote" data-pid="${pid}">Vote</button>
    </div>`;
  }).join('');
  res.type('html').send(page('Meeting', `
    <div class="meet">
      <section class="board">
        <h1>Who is the Impostor?</h1>
        <div class="plates">${plates}</div>
        <div id="status"></div>
      </section>
      <aside class="chatcol">
        <div id="chat" class="chat"></div>
        <form id="say"><input name="text" placeholder="Message" maxlength="300" autocomplete="off">
        <button class="btn">Send</button></form>
      </aside>
      <div class="result" id="result" hidden></div>
    </div>
  `, `/static/vote.js`));
});

function page(title, body, script, inlineData, module) {
  // NOTE: inlineData is a tiny JSON bootstrap. It is emitted as a *data*
  // attribute (read by the external script), never as inline JS, so the
  // strict script-src 'self' holds.
  const dataAttr = inlineData ? ` data-boot="${escapeHtml(inlineData)}"` : '';
  return `<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escapeHtml(title)}</title><link rel="stylesheet" href="/static/style.css"></head>
<body${dataAttr}><div class="wrap">${body}</div>
${script ? `<script${module ? ' type="module"' : ''} src="${script}"></script>` : ''}</body></html>`;
}

app.listen(PORT, () => console.log(`AmongSus on ${ORIGIN}`));
