'use strict';
// Part 1 -- "Out of Bounds". Sealed reactor vault, no door. The flag is sent
// when the server sees you inside it.
//
// INTENDED BUG: movement validation checks the *endpoint* of each position
// update (inside a wall? too far from the previous one?) but never sweeps the
// segment between them. MAX_STEP is sized for lag spikes (a stalled client
// legitimately catches up ~1.5 units), and the walls are thinner than that,
// so a small hand-made offset hops straight over a wall.

const MAX_STEP = 1.5;      // units per update, "generous for lag"
const RADIUS = 0.3;        // player radius
const MAX_RATE = 60;       // updates per second (sustained)
const RATE_BURST = 240;    // updates that may arrive at once after a network stall
const BOUNDS = 20;      // the hull: nothing playable lies outside it
const MAX_Y = 2.5;      // jump apex on top of the tallest prop an honest client can reach

// walls: [x1, z1, x2, z2]  (axis-aligned boxes, 0.5 thick)
const WALLS = [
  // outer hull
  [-20, -20.5, 20, -20], [-20, 20, 20, 20.5], [-20.5, -20, -20, 20], [20, -20, 20.5, 20],
  // cafeteria divider with a gap
  [-20, -2.25, -4, -1.75], [4, -2.25, 20, -1.75],
  // storage nook
  [8, 6, 8.5, 18],
  // sealed vault (reactor): x 11..17, z 9..17, no door
  [11, 9, 17.5, 9.5], [11, 16.5, 17.5, 17], [11, 9, 11.5, 17], [17, 9, 17.5, 17],
];
const VAULT = [11.5, 9.5, 17, 16.5];
const SPAWN = [-12, 0, 12];

function hitsWall(x, z) {
  for (const w of WALLS) {
    if (x > w[0] - RADIUS && x < w[2] + RADIUS && z > w[1] - RADIUS && z < w[3] + RADIUS) return true;
  }
  return false;
}

const ACK_MS = 100;        // position echo rate (<=10 Hz): the server tells the client where it put it

exports.create = ({ send, flag }) => {
  let pos = { x: SPAWN[0], y: SPAWN[1], z: SPAWN[2] };
  let win = false;
  let bucketT = Date.now(), tokens = RATE_BURST;
  let ackT = 0;             // last position echo

  return {
    onMessage(m, now) {
      if (m.t === 'hello') {
        send({ t: 'init', mode: 'oob', walls: WALLS, vault: VAULT, spawn: SPAWN, speed: 6, bounds: BOUNDS });
        return;
      }
      if (m.t !== 'pos') return;
      if (win) return; // the round is over: you stay in the vault (late/queued updates cannot pull you out)
      tokens = Math.min(RATE_BURST, tokens + (now - bucketT) / 1000 * MAX_RATE); bucketT = now;
      if (tokens < 1) return;
      tokens -= 1;
      const { x, y, z } = m;
      if (![x, y, z].every(Number.isFinite)) return;
      if (Math.abs(x) > BOUNDS || Math.abs(z) > BOUNDS || y < 0 || y > MAX_Y) return;
      if (Math.hypot(x - pos.x, z - pos.z) > MAX_STEP) { send({ t: 'rubber', ...pos }); return; }
      if (hitsWall(x, z)) { send({ t: 'rubber', ...pos }); return; }
      const jump = Math.hypot(x - pos.x, z - pos.z);
      pos = { x, y, z };
      // Echo the position we actually accepted, carrying the client's own sequence number, at
      // <=10 Hz. An honest client claims exactly where it is, so the echo matches what it had at
      // that sequence and nothing moves. A client that doctors its outgoing 'pos' (e.g. adds an
      // offset to hop the wall) gets its real avatar reconciled onto the position it claimed --
      // so the hack actually shows on screen.
      // An abnormally large step (a doctored claim) and the winning position are always echoed at once,
      // never dropped by the 10 Hz limit -- otherwise the flag could arrive while the avatar stays outside.
      const inside = x > VAULT[0] && x < VAULT[2] && z > VAULT[1] && z < VAULT[3];
      // Those forced echoes carry f:1 so the client applies them even when the update was held back so
      // long (e.g. in an intercepting proxy) that it no longer remembers where it was at that sequence.
      const forced = jump > 0.6 || inside;
      if (now - ackT >= ACK_MS || forced) { ackT = now; send({ t: 'ack', n: Number.isFinite(m.n) ? m.n : 0, x, y, z, ...(forced ? { f: 1 } : {}) }); }
      if (!win && inside) {
        win = true;
        send({ t: 'flag', flag });
      }
    },
  };
};
