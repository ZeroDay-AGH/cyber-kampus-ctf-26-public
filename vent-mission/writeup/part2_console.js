// Sus Arena part 2 ("Impostor Rush") -- console auto-aim reference solver.
//
// HOW TO USE
//   1. Open your challenge instance, click START, and start a run (pointer locked, playing).
//   2. Open DevTools (F12) -> Console, paste this whole file, press Enter.
//   3. YOU walk with WASD / Space (movement is yours). The script turns the view onto the
//      nearest dangerous impostor and fires for you. Toggle it off/on with the ']' key
//      (or paste again to remove it).
//
// It needs no debug build and changes nothing on the server. It works entirely against the
// shipped client: it grabs the live WebSocket, re-asks the handshake for the session key,
// decodes the (encrypted) snapshot stream with window.SusNet, rebuilds the collision world
// with window.SusPhysics for line-of-sight, and drives the real client with synthetic mouse
// events -- so every shot it fires is the client's own, correctly signed, frame.
//
// Movement stays yours, but remember this is a mouse-look FPS: W is "forward where the view
// points", and the view points wherever the aim has swung. When no enemy is in range the
// script leaves the mouse alone so you can steer freely. While it is actually taking a shot it
// briefly holds your movement keys still (strafing would make the shot drift) and hands walking
// back the instant the target is down -- so you stop for the kill and move between fights.
(() => {
  'use strict';
  if (window.__susAim) { window.__susAim.stop(); return; }

  const NET = window.SusNet, PH = window.SusPhysics;
  if (!NET || !PH) { alert('[susaim] run this on the game page (window.SusNet / SusPhysics missing).'); return; }

  // ---- status chip ----------------------------------------------------------
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147483647;pointer-events:none;' +
    'font:12px/1.4 ui-monospace,Consolas,monospace;color:#9deeff;background:rgba(4,7,14,.82);' +
    'padding:6px 10px;border:1px solid rgba(157,238,255,.35);border-radius:6px;white-space:pre';
  document.body.appendChild(box);
  const status = (s) => { box.textContent = '[susaim] ' + s; };

  // ---- aim sensitivity (must match the client exactly) ----------------------
  let sens = 2.5, inv = false;
  try { const s = JSON.parse(localStorage.getItem('susarena.settings.v1')); if (s && typeof s === 'object') { if (Number.isFinite(s.sens)) sens = s.sens; inv = !!s.inv; } } catch {}
  sens = Math.max(0.05, Math.min(30, sens));
  const YAW = 0.022 * Math.PI / 180, K = YAW * sens; // radians of view per unit of injected mouse movement
  const AIM_EPS = 0.02; // radians (~1.1 deg): only fire once the view is this close to the target, so the frozen shot lands

  // ---- state ----------------------------------------------------------------
  let live = null, key = null, ctr = 0, locked = false; // locked = inbound counter synced
  let cfg = null, W = null, EYE = 1.6, RANGE = 60;
  let px = 0, py = 0, pz = 0;                 // player position (server-authoritative, from snapshots)
  let yaw = 0, pitch = 0;                       // our running estimate of the view angles (seeded from init, resynced from every shot we fire)
  let kinds = [], kindOf = {};                 // bot kind table + per-id kind (for head height / radius)
  let snap = null, lastHp = 100, lastKills = 0;
  let enabled = true, firing = false, riflePicked = false, done = false;
  const DEF = { h: 1.8, muzzle: 1.3, r: 0.5 };

  const wrap = (a) => { while (a > Math.PI) a -= 2 * Math.PI; while (a < -Math.PI) a += 2 * Math.PI; return a; };
  const clampPitch = (p) => Math.max(-1.45, Math.min(1.45, p));
  const KNOWN = new Set(['s', 'started', 'hit', 'kill', 'dead', 'flag', 'shot', 'hurt', 'miss', 'fix', 'rubber', 'ack']);

  // ---- synthetic input (drives the shipped client's own handlers) -----------
  function look(dYaw, dPitch) {
    const mx = -dYaw / K;
    const my = (inv ? dPitch : -dPitch) / K;
    window.dispatchEvent(new MouseEvent('mousemove', { movementX: mx, movementY: my, bubbles: true }));
  }
  function pickRifle() { // weapon slot 1 = rifle (the only one that shoots)
    window.dispatchEvent(new KeyboardEvent('keydown', { code: 'Digit1', key: '1', bubbles: true }));
    window.dispatchEvent(new KeyboardEvent('keyup', { code: 'Digit1', key: '1', bubbles: true }));
    riflePicked = true;
  }
  function startFire() { if (firing) return; if (!riflePicked) pickRifle(); window.dispatchEvent(new MouseEvent('mousedown', { button: 0, bubbles: true })); firing = true; }
  function stopFire() { if (!firing) return; window.dispatchEvent(new MouseEvent('mouseup', { button: 0, bubbles: true })); firing = false; }

  // ---- hold the player still for the shot --------------------------------------------------
  // Your WASD stays yours, but while the script is lining up and firing a shot it freezes your
  // movement: strafing translates you between the snapshot it aimed from and the moment the shot
  // leaves, which drifts the round off a distant head. We track which movement keys YOU hold (real
  // key events only) and, to freeze, send a keyup for each; to resume, a keydown for the ones still
  // held. Our own synthetic keys are untrusted, so they never pollute the tracking.
  const MOVE = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Space']);
  const held = new Set();
  let frozen = false;
  function dispatchKey(type, code) {
    const key = code === 'Space' ? ' ' : code.startsWith('Key') ? code.slice(3).toLowerCase() : code;
    window.dispatchEvent(new KeyboardEvent(type, { code, key, bubbles: true }));
  }
  function onMoveKey(e) {
    if (!e.isTrusted || !MOVE.has(e.code)) return;      // ignore our own synthetic keys
    if (e.type === 'keydown') { held.add(e.code); if (frozen) dispatchKey('keyup', e.code); } // stay still even if you press mid-shot
    else held.delete(e.code);
  }
  function freezeMove() { if (frozen) return; frozen = true; for (const c of held) dispatchKey('keyup', c); }
  function resumeMove() { if (!frozen) return; frozen = false; for (const c of held) dispatchKey('keydown', c); }
  window.addEventListener('keydown', onMoveKey, true);
  window.addEventListener('keyup', onMoveKey, true);

  // ---- capture the live socket, then re-request the key ---------------------
  const protoSend = WebSocket.prototype.send;
  WebSocket.prototype.send = function (d) {
    if (!live && typeof this.url === 'string' && /\/ws(\?|$)/.test(this.url)) attach(this);
    return protoSend.apply(this, arguments);
  };
  function attach(sock) {
    live = sock;
    WebSocket.prototype.send = protoSend;            // stop patching the prototype
    live.send = function (d) { try { sniffOut(d); } catch {} return protoSend.apply(this, arguments); };
    const prev = sock.onmessage;                      // chain the client's own handler first
    sock.onmessage = function (e) { if (prev) prev.call(this, e); try { onFrame(e); } catch {} };
    protoSend.call(live, JSON.stringify({ t: 'hello' })); // same key is re-sent in a plain 'init'
    status('socket captured, asking for key...');
  }

  function sniffOut(d) { // our own client's outbound frames: resync the true view angles from each shot we fire
    if (typeof d !== 'string') return;
    const m = JSON.parse(d);
    if (m.t === 'shoot') { if (Number.isFinite(m.yaw)) yaw = m.yaw; if (Number.isFinite(m.pitch)) pitch = m.pitch; }
    else if (m.t === 'pos' && snap === null) { px = m.x; py = m.y; pz = m.z; }
  }
  const seedYaw = () => { yaw = (cfg && cfg.a && Number.isFinite(cfg.a.yaw)) ? cfg.a.yaw : 0; pitch = 0; }; // the view angle a fresh round starts at

  function onFrame(e) {
    if (typeof e.data === 'string') {            // only 'init' arrives in the clear
      const m = JSON.parse(e.data);
      if (m.t === 'init' && m.key) { adoptInit(m); }
      return;
    }
    if (!key) return;                            // can't decode until the key lands
    let m = null;
    if (!locked) {                               // find the absolute inbound counter once
      for (let g = 0; g <= 20000; g++) { try { const o = NET.decode(key, g, e.data); if (o && KNOWN.has(o.t)) { m = o; ctr = g + 1; locked = true; break; } } catch {} }
      if (!locked) return;
    } else {
      try { m = NET.decode(key, ctr++, e.data); }
      catch { for (let g = ctr; g <= ctr + 60; g++) { try { const o = NET.decode(key, g, e.data); if (o && KNOWN.has(o.t)) { m = o; ctr = g + 1; break; } } catch {} } }
    }
    if (m) handle(m);
  }

  function adoptInit(m) {
    key = NET.keyFromHex(m.key);
    cfg = m; EYE = (m.phys && m.phys.EYE) || 1.6; RANGE = m.range || 60;
    kinds = m.kinds || [];
    try { W = PH.makeWorld(m.map); } catch (e) { status('world build failed: ' + e.message); }
    seedYaw();
    status('key acquired, syncing snapshots...');
  }
  function handle(m) {
    if (m.t === 'started') { kindOf = {}; (m.bots || []).forEach((k, id) => { kindOf[id] = k; }); riflePicked = false; seedYaw(); }
    else if (m.t === 's') { snap = m; if (Number.isFinite(m.x)) { px = m.x; py = m.y; pz = m.z; } lastHp = m.hp; lastKills = m.kills; }
    else if (m.t === 'flag') { done = true; stopFire(); status('FLAG: ' + m.flag); }
    else if (m.t === 'dead') { stopFire(); snap = null; } // idle until the next round's snapshots arrive
  }

  // ---- target choice: the most urgent impostor we actually have a line on ---
  function kindFor(id) { const k = kinds[kindOf[id]]; return k || DEF; }
  function pickTarget() {
    if (!snap || !W || !Array.isArray(snap.b)) return null;
    const oy = py + EYE, b = snap.b;
    let best = null, bestKey = Infinity;
    for (let i = 0; i + 5 < b.length; i += 6) {
      const id = b[i], bx = b[i + 1] / 100, by = b[i + 2] / 100, bz = b[i + 3] / 100, state = b[i + 4], ms = b[i + 5];
      const dx = bx - px, dz = bz - pz, dist = Math.hypot(dx, dz);
      if (dist > RANGE - 2 || dist < 1e-3) continue;
      const k = kindFor(id);
      let aimY = by + k.h * 0.82;               // head zone (server counts >= 0.74*h as a head shot)
      if (!W.los(px, oy, pz, bx, aimY, bz)) { aimY = by + k.h * 0.5; if (!W.los(px, oy, pz, bx, aimY, bz)) continue; } // no line even to the body: skip
      // urgency: a bot aiming at us (state 2), soonest shot first; otherwise the nearest one
      const rank = state === 2 ? (ms || 1) : 1e6 + dist;
      if (rank < bestKey) { bestKey = rank; best = { id, dist, yaw: Math.atan2(dx, dz), pitch: Math.atan2(aimY - oy, Math.max(0.001, dist)), state }; }
    }
    return best;
  }

  // ---- main loop ------------------------------------------------------------
  let raf = 0;
  function tick() {
    raf = requestAnimationFrame(tick);
    if (done || !enabled) return;
    if (!live || live.readyState !== 1) { status('waiting for socket...'); return; }
    if (!key) { status('waiting for key...'); return; }
    if (!locked || !snap) { status('syncing stream...'); return; }
    const t = pickTarget();
    if (!t) { stopFire(); resumeMove(); status(`armed - walk freely - no target - hp ${Math.round(lastHp)} kills ${lastKills}`); return; }
    freezeMove();                                 // stand still so the shot is accurate; walking resumes the moment the target is gone
    const dyaw = wrap(t.yaw - yaw), dpitch = t.pitch - pitch;
    look(dyaw, dpitch);
    yaw = wrap(yaw + dyaw); pitch = clampPitch(t.pitch);
    const onTarget = Math.abs(dyaw) < AIM_EPS && Math.abs(dpitch) < AIM_EPS;
    if (onTarget) startFire(); else stopFire();   // hold fire until the view has settled onto it
    status(`LOCK #${t.id}${t.state === 2 ? '!' : ''} ${t.dist.toFixed(0)}m ${onTarget ? 'FIRE' : 'aim'} - hp ${Math.round(lastHp)} kills ${lastKills}`);
  }

  // ---- toggle / teardown ----------------------------------------------------
  function onKey(e) { if (e.code === 'BracketRight') { enabled = !enabled; if (!enabled) { stopFire(); resumeMove(); } status(enabled ? 'ON' : 'OFF (]=toggle)'); } }
  window.addEventListener('keydown', onKey, true);
  window.__susAim = {
    stop() { enabled = false; done = true; cancelAnimationFrame(raf); stopFire(); resumeMove(); window.removeEventListener('keydown', onKey, true); window.removeEventListener('keydown', onMoveKey, true); window.removeEventListener('keyup', onMoveKey, true); if (live) try { delete live.send; } catch {} WebSocket.prototype.send = protoSend; box.remove(); delete window.__susAim; console.log('[susaim] removed'); },
  };

  status('starting...');
  raf = requestAnimationFrame(tick);
  console.log('[susaim] running. You walk (WASD); it aims+shoots. ] toggles, re-paste removes.');
})();
