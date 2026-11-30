'use strict';
// Part 2 -- "Impostor Rush". Get from the spawn room to the beacon alive, through
// a multi-level map held by a few dozen armed impostors. The server is
// authoritative for everything that matters: where you are (budgeted, swept,
// sliding movement on the shared map physics -- no teleport, no flying), what
// your shots hit (ray against map + bots, fire-rate capped) and what the bots do
// (hitscan along the line your eye <-> its body centre, so whatever can shoot you
// is in your view, with a telegraphed wind-up before every shot).
// Honest clients are never corrected; a client that drifts far from what the
// server allowed gets a 'fix' it is expected to ease towards.

const load = (name) => { // works both from the repo layout and from the assembled image
  for (const p of [`./${name}`, `./public/${name}`, `../common/public/${name}`]) {
    try { return require(p); } catch (e) { if (e.code !== 'MODULE_NOT_FOUND') throw e; }
  }
  throw new Error(`cannot load ${name}`);
};
const P = load('physics.js');
const M = load('map.js');
const W = P.makeWorld(M.map);

const SPEED = 6;              // player units/s (client uses the same)
const SLACK = 1.1;            // budget refill = SPEED * SLACK per second
const BUDGET_MAX = 4.5;       // lag allowance: distance that may arrive in one burst
const FIX_ERR = 0.6, FIX_MS = 150; // only correct a client that is this far off, this often
// vertical envelope: a jump (v0 5.4, g 18) tops out at 0.81; anything in the air must come down
const APEX = 0.9, HANG = 0.6, G_ENV = 12, GROUNDED = 0.2;
const HP = 100;
const TIME_LIMIT = 75;         // seconds per attempt
const SHOT_INTERVAL = 90;     // ms between player shots (bucket of 2 absorbs jitter)
const RANGE = 90;             // player weapon range (matches the sniper's reach, so a sniper firing on you is never beyond retaliation)
const DMG_BODY = 40, DMG_HEAD = 999, HEAD = 0.74; // head = top part of the cylinder. A headshot is an instant kill (see shoot handler); DMG_HEAD is only what 'init' advertises to the client.
const SEND_R = 50;            // a bot enters the snapshots once it is this close or awake, and then stays in them
const VENT_RISE = 0.7;        // seconds a bot needs to climb out of a vent (it cannot shoot yet)
const HOLD = 0.6;             // wind-up progress an alert bot keeps while it waits for you (held angle)
const REPEEK = 0.2;           // ... and the shortest one when you re-peek a bot that was already winding up
const MIN_REACQ = 0.3;        // shortest wind-up, even for a bot that already had you lined up
const HOLD_MS = 4000;         // how long a bot keeps its angle pre-aimed at where it last saw you
const FIRE_HEAR = 40, FOOT_HEAR = 12; // gunfire / footstep noise radius that alerts a bot's group
const KINDS = [
  // muzzle: height of the gun; lat: how much your sideways speed spoils its aim.
  // Tuned lethal: a lone grunt kills in ~4 hits, a heavy in ~3, a sniper in ~2; once a few have
  // their angle a crossfire drops a standing player in well under a second.
  { name: 'grunt', hp: 100, r: 0.5, h: 1.8, muzzle: 1.3, speed: 4.8, range: 38, sight: 24, windup: 0.4, interval: 0.6, dmg: 23, acc: 0.85, lat: 0.6 },
  { name: 'heavy', hp: 250, r: 0.62, h: 2.2, muzzle: 1.6, speed: 3.2, range: 34, sight: 24, windup: 0.5, interval: 0.35, dmg: 30, acc: 0.78, lat: 0.5 },
  { name: 'sniper', hp: 80, r: 0.5, h: 1.8, muzzle: 1.3, speed: 0, range: 90, sight: 45, windup: 0.95, interval: 1.5, dmg: 60, acc: 0.95, lat: 0.85 }, // hp 80: a headshot (60) no longer one-taps it -- two to kill
];
// What a player can see of a bot: rings of points around the drawn body (the client keeps the
// whole model inside the radius r unless the bot is aiming) plus the top of the head.
// Used to wake dormant bots (if you can see any part of one, it has noticed you) and by
// tools/peekcheck.cjs, so the check and the game agree.
const BODY_RINGS = [[0.03, 1], [0.3, 1], [0.52, 1], [0.74, 1], [0.93, 0.75]]; // [height / h, radius / r]
const RING = Array.from({ length: 8 }, (_, i) => [Math.cos(i * Math.PI / 4), Math.sin(i * Math.PI / 4)]);
function bodyPoints(k, x, y, z) {
  const out = [[x, y + k.h - 0.02, z]];
  for (const [f, q] of BODY_RINGS) for (const [c, s] of RING) out.push([x + c * k.r * q, y + f * k.h, z + s * k.r * q]);
  return out;
}
function bodyVisible(ex, ey, ez, k, x, y, z) {
  if (W.los(ex, ey, ez, x, y + k.muzzle, z) || W.los(ex, ey, ez, x, y + k.h - 0.02, z)) return true;
  for (const [f, q] of BODY_RINGS) for (const [c, s] of RING) if (W.los(ex, ey, ez, x + c * k.r * q, y + f * k.h, z + s * k.r * q)) return true;
  return false;
}
// A dormant bot notices the player on sight within k.sight. Bots that are meant to be out of
// sight (not 'guard' / 'strafe', see map.js) notice from much further: there is no place from
// which a player can look at a "hidden" bot that just stands there.
const HIDE_SIGHT = 70;
// Open bots (guards/strafers that stand in the open) notice the player anywhere they have a clear
// line out to their full weapon range -- no short "wake radius" to pre-fire them from. Hidden bots
// keep the large HIDE_SIGHT so there is still nowhere to watch a motionless one from (peekcheck).
const sightOf = (d, k) => (d.open ? Math.max(k.range, k.sight) : HIDE_SIGHT);
exports.bodyPoints = bodyPoints; exports.bodyVisible = bodyVisible; exports.sightOf = sightOf;
const A = M.area;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const inZone = (z, x, y) => x > z[0] && x < z[2] && y > z[1] && y < z[3];

exports.tickHz = 20;
exports.secure = true; // the server encodes snapshots and authenticates pos/shoot (see common/public/net.js)
exports.KINDS = KINDS; // for tools/

exports.create = ({ send, flag }) => {
  let st = null; // null until 'start'
  let wy = 0;    // feet height used while sweeping a move

  function reset(now) {
    const bots = M.bots.map((d, id) => {
      const k = KINDS[d.k], y = W.ground(d.home[0], d.home[1], d.home[2] + 0.1);
      return { id, d, k, x: d.home[0], y, z: d.home[1], hp: k.hp, alive: true,
        hidden: d.mode === 'vent', awake: false, rise: 0, react: 0,
        seeing: false, known: false, lock: 0, fire: 0, cd: 0, shots: 0,
        ps: 0, pt: 0, pi: 0, dir: 1, lx: 0, lz: 0, seenT: -1e9, known2: -1e9, scan: Math.random() * 6.28 };
    });
    st = { x: M.a.x, y: M.a.y, z: M.a.z, hp: HP, kills: 0, over: false, bots, t0: now, last: now,
      shots: 2, shotT: now, budget: BUDGET_MAX, moveT: now, fixT: 0, air: 0, airT: 0, h0: 0, gy: M.a.y,
      fired: new Uint8Array(M.groups.length), tick: 0,
      hx: new Float64Array(5).fill(M.a.x), hy: new Float64Array(5).fill(M.a.y), hz: new Float64Array(5).fill(M.a.z), ht: new Float64Array(5).fill(now), hi: 0,
      vx: 0, vy: 0, vz: 0 };
    send({ t: 'started', x: st.x, y: st.y, z: st.z, hp: HP, time: TIME_LIMIT, bots: M.bots.map((b) => b.k) });
  }

  // ---- player movement ------------------------------------------------------------------
  // Walk from the current position towards (tx,tz) in 0.1 steps, sliding along
  // whatever blocks a body at height wy, stepping up low ledges, and spending
  // budget for every unit actually travelled.
  function walk(tx, tz) {
    for (let pass = 0; pass < 4; pass++) {
      const dx = tx - st.x, dz = tz - st.z, d = Math.hypot(dx, dz);
      if (d < 1e-9 || st.budget <= 0) return;
      const n = Math.ceil(d / 0.1), sx = dx / n, sz = dz / n;
      let stuck = true;
      for (let i = 0; i < n; i++) {
        let cx = st.x + sx, cz = st.z + sz; // land exactly on the target, not an ulp beside it
        if (Math.abs(cx - tx) < 1e-9) cx = tx;
        if (Math.abs(cz - tz) < 1e-9) cz = tz;
        if (W.blocked(cx, st.z, wy)) cx = st.x;
        else if (cx !== st.x) { const g = W.ground(cx, st.z, wy); if (g > wy) wy = g; }
        if (W.blocked(cx, cz, wy)) cz = st.z;
        let len = Math.hypot(cx - st.x, cz - st.z);
        if (len === 0) break;
        if (len > st.budget) { // out of budget: go as far as it reaches (x leg, then z leg, both checked) and stop
          const f = st.budget / len; cx = st.x + (cx - st.x) * f; cz = st.z + (cz - st.z) * f; len = st.budget;
          if (W.blocked(cx, st.z, wy) || W.blocked(cx, cz, wy)) return;
        }
        st.x = cx; st.z = cz; st.budget -= len; stuck = false;
        const g = W.ground(cx, cz, wy); if (g > wy) wy = g;
        if (st.budget <= 0) return;
      }
      if (stuck) return;
    }
  }

  function move(m, now) {
    const { x, z } = m;
    if (!Number.isFinite(x) || !Number.isFinite(z)) return;
    const el = clamp((now - st.moveT) / 1000, 0, 1); st.moveT = now;
    st.budget = Math.min(BUDGET_MAX, st.budget + SPEED * SLACK * el);
    // how high may the feet be right now?
    let top = st.gy + APEX;
    if (st.air) { const ta = (now - st.airT) / 1000 - HANG; top = st.h0 + APEX - (ta > 0 ? 0.5 * G_ENV * ta * ta : 0); }
    const cy = Number.isFinite(m.y) ? Math.min(m.y, top) : st.y;
    wy = Math.max(st.y, cy);
    walk(clamp(x, A.x1, A.x2), clamp(z, A.z1, A.z2));
    const g = W.ground(st.x, st.z, wy);
    const y = Math.max(g, Math.min(cy, W.ceiling(st.x, st.z, g) - P.H));
    if (y <= g + GROUNDED) st.air = 0;
    else if (!st.air) { st.air = 1; st.airT = now; st.h0 = st.gy; }
    st.y = y; if (!st.air) st.gy = g;
    if (Math.hypot(x - st.x, z - st.z) > FIX_ERR && now - st.fixT >= FIX_MS) {
      st.fixT = now;
      send({ t: 'fix', n: Number.isFinite(m.n) ? m.n : 0, x: st.x, y: st.y, z: st.z });
    }
  }

  // ---- player shots ---------------------------------------------------------------------
  // Ray from the eye: the map stops it; otherwise the first bot cylinder it enters is hit.
  function trace(yaw, pitch) {
    const cp = Math.cos(pitch);
    const dx = Math.sin(yaw) * cp, dy = Math.sin(pitch), dz = Math.cos(yaw) * cp;
    const ox = st.x, oy = st.y + P.EYE, oz = st.z, a = dx * dx + dz * dz;
    let bt = W.ray(ox, oy, oz, dx, dy, dz, RANGE), best = null, head = false;
    if (a < 1e-9) return null;
    for (const b of st.bots) {
      if (!b.alive || b.hidden) continue;
      const rx = ox - b.x, rz = oz - b.z, r = b.k.r;
      const bb = 2 * (dx * rx + dz * rz), c = rx * rx + rz * rz - r * r;
      const disc = bb * bb - 4 * a * c;
      if (disc < 0) continue;
      const sq = Math.sqrt(disc);
      let t0 = (-bb - sq) / (2 * a), t1 = (-bb + sq) / (2 * a);
      if (t1 < 0) continue;
      if (t0 < 0) t0 = 0;
      const ry = oy - b.y;
      if (Math.abs(dy) > 1e-9) { // clip to the slab 0..h
        const ta = -ry / dy, tb = (b.k.h - ry) / dy;
        t0 = Math.max(t0, Math.min(ta, tb)); t1 = Math.min(t1, Math.max(ta, tb));
      } else if (ry < 0 || ry > b.k.h) continue;
      if (t0 > t1 || t0 >= bt) continue;
      bt = t0; best = b; head = ry + dy * t0 >= b.k.h * HEAD;
    }
    return best && { b: best, head };
  }

  function wake(g, now, ox, oz) {
    if (st.fired[g]) return;
    st.fired[g] = 1;
    for (const b of st.bots) {
      if (b.d.g !== g || !b.alive) continue;
      b.awake = true; b.react = 0.18 + Math.random() * 0.17; b.pt = 0.2 + Math.random() * 0.6;
      // the group is told where the player (or the noise) was: it pre-aims there and holds the angle
      b.lx = Number.isFinite(ox) ? ox : st.x; b.lz = Number.isFinite(oz) ? oz : st.z; b.known2 = now;
      if (b.hidden) { b.hidden = false; b.rise = VENT_RISE; }
    }
  }
  // Noise: gunfire (loud, far) and footsteps/jumps (quiet, near) alert the groups around their origin
  // and point them at it. This is what stops a player pre-firing holding bots around a corner.
  function hear(now, radius, ox, oz) {
    for (const b of st.bots) {
      if (!b.alive || st.fired[b.d.g]) continue;
      if (Math.hypot(b.x - ox, b.z - oz) <= radius) wake(b.d.g, now, ox, oz);
    }
  }

  // ---- bots -----------------------------------------------------------------------------
  function stepTo(b, tx, tz, dist) { // straight line along an authored segment; true when there
    const dx = tx - b.x, dz = tz - b.z, d = Math.hypot(dx, dz);
    if (d <= dist) { b.x = tx; b.z = tz; return true; }
    b.x += dx / d * dist; b.z += dz / d * dist; return false;
  }
  function settle(b, dt) { // follow stairs and ramps, drop off ledges
    const g = W.ground(b.x, b.z, b.y);
    b.y = g >= b.y ? g : Math.max(g, b.y - 12 * dt);
  }

  function shoot(b, dist) {
    // Aim error grows with range and with how fast the target moves across the line of fire.
    const k = b.k, ux = (st.x - b.x) / (dist || 1), uz = (st.z - b.z) / (dist || 1);
    const vlat = Math.abs(st.vx * uz - st.vz * ux);
    let p = k.acc * (dist <= 10 ? 1 : 1 - 0.5 * (dist - 10) / (k.range - 10));
    // a bot already lined up on this spot is only lightly thrown off by your strafe, so a brief peek
    // in front of a held angle is not a free trade
    p *= 1 - k.lat * Math.min(1, vlat / SPEED) * (b.lock > 0.8 ? 0.4 : 1);
    if (Math.abs(st.vy) > 1.5) p *= 0.8;
    const hit = Math.random() < clamp(p, 0.05, 0.95);
    send({ t: 'shot', id: b.id, hit: hit ? 1 : 0 });
    if (hit) {
      st.hp = Math.max(0, st.hp - k.dmg);
      send({ t: 'hurt', id: b.id, dmg: k.dmg, hp: st.hp, x: +b.x.toFixed(2), y: +(b.y + k.muzzle).toFixed(2), z: +b.z.toFixed(2) });
    }
  }

  function think(b, dt, now) {
    const k = b.k, d = b.d;
    if (b.rise > 0) { b.rise -= dt; return; }
    // movement along authored points
    if (d.mode === 'peek') {
      if (b.ps === 0) { if ((b.pt -= dt) <= 0) { b.ps = 1; b.shots = 0; } }
      else if (b.ps === 1) { if (stepTo(b, d.to[0], d.to[1], k.speed * dt)) { b.ps = 2; b.pt = 1.5; } }
      else if (b.ps === 2) { if ((b.pt -= dt) <= 0 || b.shots >= 1) { b.ps = 3; } }
      else if (stepTo(b, d.home[0], d.home[1], k.speed * dt)) { b.ps = 0; b.pt = 0.6 + Math.random() * 0.7; }
    } else if (d.mode === 'strafe') {
      const t = b.dir > 0 ? d.to : d.home;
      if (stepTo(b, t[0], t[1], k.speed * 0.8 * dt)) b.dir = -b.dir;
    } else if (d.mode === 'vent') {
      if (b.pi < d.path.length) { if (stepTo(b, d.path[b.pi][0], d.path[b.pi][1], k.speed * dt)) b.pi++; }
      else { // hunt: head for where the player was last seen, keep some distance
        const tx = (b.seenT > -1e8 ? b.lx : st.x) + (b.id % 2 ? 0.7 : -0.7), tz = b.seenT > -1e8 ? b.lz : st.z; // the pair does not converge on one spot
        const dx = tx - b.x, dz = tz - b.z, dd = Math.hypot(dx, dz);
        if (dd > (b.seeing ? 7 : 0.5)) {
          const n = Math.max(1, Math.ceil(k.speed * dt / 0.15)), s = k.speed * dt / n / dd;
          for (let i = 0; i < n; i++) W.slide(b, dx * s, dz * s);
        }
      }
    }
    if (k.speed) settle(b, dt);

    // line of sight, wind-up, fire
    const px = st.x - b.x, pz = st.z - b.z, dist = Math.hypot(px, pz);
    // eye <-> body centre at gun height: the same line the player looks along, so a bot that can
    // shoot is on screen, and one that is completely out of view cannot shoot
    const see = dist <= k.range && W.los(st.x, st.y + P.EYE, st.z, b.x, b.y + k.muzzle, b.z);
    if (b.cd > 0) b.cd -= dt;
    if (b.react > 0) { b.react -= dt; b.seeing = false; return; }
    if (see) {
      if (!b.seeing) { // (re)start the wind-up; a bot holding its angle on this spot fires almost at once
        b.seeing = true;
        const held = now - b.seenT < HOLD_MS || now - (b.known2 || -1e9) < HOLD_MS;
        b.fire = held ? Math.max(b.cd, REPEEK, (1 - b.lock) * k.windup * 0.4) : Math.max(b.cd, MIN_REACQ, (1 - b.lock) * k.windup);
      }
      b.lx = st.x; b.lz = st.z; b.seenT = now;
      b.lock = Math.min(1, b.lock + dt / k.windup);
      if ((b.fire -= dt) <= 0) {
        shoot(b, dist); b.shots++;
        b.cd = b.fire = k.interval * (0.9 + Math.random() * 0.2);
      }
    } else { b.seeing = false; b.lock = Math.max(HOLD, b.lock - dt * 0.3); } // holds its angle pre-aimed at your last spot
  }

  return {
    onMessage(m, now) {
      if (m.t === 'hello') {
        send({ t: 'init', mode: 'rush', map: M.map, area: A, a: M.a, b: M.b, vents: M.vents,
          speed: SPEED, hp: HP, time: TIME_LIMIT, shotInterval: SHOT_INTERVAL, range: RANGE,
          dmg: { body: DMG_BODY, head: DMG_HEAD, headFrom: HEAD }, ventRise: VENT_RISE,
          phys: { R: P.R, H: P.H, EYE: P.EYE, STEP: P.STEP, GRAV: P.GRAV, JUMP_V: P.JUMP_V },
          kinds: KINDS.map((k) => ({ name: k.name, hp: k.hp, r: k.r, h: k.h, muzzle: k.muzzle, speed: k.speed, range: k.range, windup: k.windup, interval: k.interval, dmg: k.dmg })) });
        return;
      }
      if (m.t === 'start') { if (!st || st.over || st.hp <= 0) reset(now); return; }
      if (!st || st.over) return;
      if (m.t === 'pos') move(m, now);
      else if (m.t === 'shoot') {
        const { yaw, pitch } = m;
        if (!Number.isFinite(yaw) || !Number.isFinite(pitch)) return;
        move(m, now); // a shot may carry the shooter's current position (same validation)
        hear(now, FIRE_HEAR, st.x, st.z); // the gunshot gives you away to every group around you
        st.shots = Math.min(2, st.shots + (now - st.shotT) / SHOT_INTERVAL); st.shotT = now;
        if (st.shots < 1) return;
        st.shots -= 1;
        const h = trace(yaw, pitch);
        if (!h) { send({ t: 'miss' }); return; }
        const b = h.b;
        // A headshot is an instant kill on any bot kind (heavies included); body shots chip hp.
        if (h.head) b.hp = 0; else b.hp -= DMG_BODY;
        wake(b.d.g, now);
        if (b.hp <= 0) { b.alive = false; st.kills++; send({ t: 'kill', id: b.id, kills: st.kills, head: h.head ? 1 : 0 }); }
        else send({ t: 'hit', id: b.id, hp: b.hp, head: h.head ? 1 : 0 });
      }
    },

    tick(now) {
      if (!st || st.over) return;
      const dt = Math.min(0.1, (now - st.last) / 1000); st.last = now; st.tick++;
      const left = TIME_LIMIT - (now - st.t0) / 1000;
      // player velocity over the last ~200 ms of validated positions
      const i0 = st.hi; st.hi = (st.hi + 1) % 5;
      const ht = (now - st.ht[i0]) / 1000 || 1;
      st.vx = (st.x - st.hx[i0]) / ht; st.vy = (st.y - st.hy[i0]) / ht; st.vz = (st.z - st.hz[i0]) / ht;
      st.hx[i0] = st.x; st.hy[i0] = st.y; st.hz[i0] = st.z; st.ht[i0] = now;
      // footsteps: moving fast or in the air is heard close by
      if (Math.hypot(st.vx, st.vz) > SPEED * 0.55 || Math.abs(st.vy) > 0.5) hear(now, FOOT_HEAR, st.x, st.z);

      for (let g = 0; g < M.groups.length; g++) {
        if (!st.fired[g] && M.groups[g].zones.some((z) => inZone(z, st.x, st.z))) wake(g, now);
      }
      for (const b of st.bots) {
        if (!b.alive || b.hidden) continue;
        if (!b.awake) { // dormant: it notices the player as soon as any part of it is in the player's view
          if ((st.tick + b.id) % 4 === 0 && Math.hypot(st.x - b.x, st.z - b.z) < sightOf(b.d, b.k)
            && bodyVisible(st.x, st.y + P.EYE, st.z, b.k, b.x, b.y, b.z)) wake(b.d.g, now);
          continue;
        }
        think(b, dt, now);
      }
      if (st.hp <= 0 || left <= 0) {
        st.over = true; send({ t: 'dead', kills: st.kills, why: st.hp <= 0 ? 'shot' : 'time' }); return;
      }
      if (Math.hypot(st.x - M.b.x, st.z - M.b.z) < M.b.r && Math.abs(st.y - M.b.y) < 1.2) {
        st.over = true; send({ t: 'flag', flag, hp: st.hp, kills: st.kills }); return;
      }
      // b: id, x*100, y*100, z*100, state, ms until its shot
      //    state 0 dormant, 1 alert, 2 aiming at you (has line of sight), 3 climbing out of a vent
      const out = [];
      for (const b of st.bots) {
        if (!b.alive || b.hidden) continue;
        if (!b.known) { // (never dropped again: a bot that flickers in and out of the snapshots pops on screen)
          if (!b.awake && (Math.abs(b.x - st.x) > SEND_R || Math.abs(b.z - st.z) > SEND_R)) continue;
          b.known = true;
        }
        const s = !b.awake ? 0 : b.rise > 0 ? 3 : b.seeing ? 2 : 1;
        out.push(b.id, Math.round(b.x * 100), Math.round(b.y * 100), Math.round(b.z * 100), s, s === 2 ? Math.max(0, Math.round(b.fire * 1000)) : 0);
      }
      send({ t: 's', ts: now, hp: st.hp, kills: st.kills, left: Math.max(0, Math.round(left * 10) / 10),
        x: +st.x.toFixed(3), y: +st.y.toFixed(3), z: +st.z.toFixed(3), b: out });
    },
  };
};
