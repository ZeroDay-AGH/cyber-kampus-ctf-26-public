'use strict';
// Part 2 map: three lanes from the spawn room (south, z = 0) to the beacon site
// (north, z = 100).  +x is east.  Main floor is y = 0.
//
//   west : yard -> stairs down -> tunnel (y = -3) -> stairs up -> site floor
//   mid  : lower mid -> double doors -> pit (y = -2) -> upper mid -> site floor,
//          or up the stairs onto the catwalk (y = 3) and drop onto the platform
//   east : long -> doors -> long lane -> ramp -> raised deck (y = 1.5) -> platform
//
// Geometry is plain data (see public/physics.js for the format); bots are
// authored by hand: a home, optionally a peek / strafe point or a dash path.

const WALL_H = 6, FLOOR = -3;
const K = { FLOOR: 0, WALL: 1, CRATE: 2, DECK: 3, BARRIER: 4, STEP: 5, PILLAR: 6 };
const boxes = [], ramps = [];
const box = (x1, z1, x2, z2, y0, y1, kind) => boxes.push([x1, z1, x2, z2, y0, y1, kind]);
const wall = (x1, z1, x2, z2, y0 = 0, y1 = WALL_H) => box(x1, z1, x2, z2, y0, y1, K.WALL);
const crate = (x1, z1, x2, z2, y0, h) => box(x1, z1, x2, z2, y0, y0 + h, K.CRATE);

// ---- floor: one slab minus the tunnel and the pit --------------------------------
const TUNNEL = [-28, 36, -13, 73], PIT = [-8, 42, 8, 58];
let slabs = [[-31, -1, 31, 101]];
for (const h of [TUNNEL, PIT]) {
  const out = [];
  for (const s of slabs) {
    if (h[0] >= s[2] || h[2] <= s[0] || h[1] >= s[3] || h[3] <= s[1]) { out.push(s); continue; }
    if (h[1] > s[1]) out.push([s[0], s[1], s[2], h[1]]);
    if (h[3] < s[3]) out.push([s[0], h[3], s[2], s[3]]);
    const z1 = Math.max(s[1], h[1]), z2 = Math.min(s[3], h[3]);
    if (h[0] > s[0]) out.push([s[0], z1, h[0], z2]);
    if (h[2] < s[2]) out.push([h[2], z1, s[2], z2]);
  }
  slabs = out;
}
for (const s of slabs) box(s[0], s[1], s[2], s[3], FLOOR, 0, K.FLOOR);

// ---- hull and lane walls -----------------------------------------------------------
wall(-31, -1, -30, 101); wall(30, -1, 31, 101); wall(-30, -1, 30, 0); wall(-30, 100, 30, 101);
// spawn room: three exits
wall(-30, 16, -24, 17); wall(-19, 16, -3, 17); wall(3, 16, 19, 17); wall(24, 16, 30, 17);
// lane dividers with one connector door each
wall(-11, 17, -10, 26); wall(-11, 30, -10, 74);
wall(10, 17, 11, 38); wall(10, 42, 11, 74);
// mid doors, long doors
wall(-10, 36, -2.5, 37); wall(2.5, 36, 10, 37);
wall(11, 34, 17, 35); wall(22, 34, 30, 35);
// site wall: tunnel exit, mid gap, (catwalk passes over a low section), long gap on the deck
wall(-30, 74, -24, 75); wall(-16, 74, -4, 75); wall(4, 74, 5, 75); wall(5, 74, 10, 75, 0, 2.7);
wall(10, 74, 20, 75); wall(28, 74, 30, 75);

// ---- west: tunnel ---------------------------------------------------------------------
for (let k = 0; k < 7; k++) box(-28, 36 + 0.75 * k, -13, 36.75 + 0.75 * k, FLOOR, -0.375 * (k + 1), K.STEP);
wall(-30, 42, -11, 43, -0.3);                    // above the tunnel mouth
box(-28, 43, -13, 66, -0.3, 0, K.DECK);          // tunnel roof
wall(-30, 66, -11, 67, -0.3);                    // above the tunnel exit
for (let k = 0; k < 8; k++) box(-28, 67 + 0.75 * k, -13, 67.75 + 0.75 * k, FLOOR, -3 + 0.375 * (k + 1), K.STEP);
box(-22, 49, -20, 51, FLOOR, -0.3, K.PILLAR); box(-22, 58, -20, 60, FLOOR, -0.3, K.PILLAR);
crate(-27.5, 53, -25.5, 55, FLOOR, 0.8); crate(-16, 61, -14, 63, FLOOR, 0.8);
// west yard
crate(-25, 23, -22, 26, 0, 2.4); crate(-17, 29, -15, 31, 0, 1.2);

// ---- mid: pit, catwalk ------------------------------------------------------------------
ramps.push([-8, 42, 8, 47, FLOOR, -2, 0, 3]);    // down into the pit (rises towards -z)
box(-8, 47, 8, 53, FLOOR, -2, K.FLOOR);
ramps.push([-8, 53, 8, 58, FLOOR, -2, 0, 2]);    // and out again
crate(-6, 49, -4, 51, -2, 1.2);
crate(-6, 24, -3, 27, 0, 2.4); crate(3, 28, 5.5, 30, 0, 1.2);
box(-7.5, 40, -4.5, 40.5, 0, 1.1, K.BARRIER);
for (let k = 0; k < 8; k++) box(6, 58 + 0.75 * k, 10, 58.75 + 0.75 * k, 0, 0.375 * (k + 1), K.STEP);
box(5, 64, 10, 80, 2.7, 3, K.DECK);              // catwalk
crate(-7, 64, -4, 67, 0, 2.4); crate(-1, 68, 1, 70, 0, 1.2);

// ---- east: long ---------------------------------------------------------------------------
crate(24, 23, 27, 26, 0, 2.4); crate(14, 27, 16, 29, 0, 1.2);
crate(25, 42, 28, 45, 0, 2.4); box(13, 48, 18, 48.5, 0, 1.1, K.BARRIER);
ramps.push([11, 54, 30, 60, 0, 0, 1.5, 2]);
box(11, 60, 30, 75, 0, 1.5, K.DECK);
crate(13, 64, 16, 67, 1.5, 2.4); crate(24, 66, 26, 68, 1.5, 1.2);

// ---- site ------------------------------------------------------------------------------------
box(4, 75, 30, 100, 0, 1.5, K.DECK);             // beacon platform
ramps.push([-2, 84, 4, 92, 0, 0, 1.5, 0]);
crate(2, 77, 4, 79, 0, 0.9);                     // hop: crate -> platform
crate(-20, 82, -17, 85, 0, 2.4); crate(-12, 88, -10, 90, 0, 1.2); crate(-8, 78, -5, 81, 0, 2.4);
crate(10, 84, 13, 87, 1.5, 2.4); crate(20, 80, 22, 82, 1.5, 1.2); crate(22, 94, 24, 96, 1.5, 1.2); crate(8, 94, 11, 97, 1.5, 2.4);
box(-30, 94, -24, 100, 0, 3.5, K.DECK);          // sniper perches
box(26, 96, 30, 100, 1.5, 4.5, K.DECK);
// spawn room dressing
crate(-9, 7, -7, 9, 0, 1.2); crate(7, 9, 10, 12, 0, 2.4); crate(-22, 4, -19, 7, 0, 2.4); crate(18, 3, 20, 5, 0, 1.2);

// ---- bots ----------------------------------------------------------------------------------------
// kind: 0 grunt, 1 heavy, 2 sniper
// mode: 'hold' (stay home, out of sight: behind a door frame), 'guard' (stay home, in the open or
//       behind low cover), 'peek' (home, out of sight <-> to), 'strafe' (home <-> to, never stops),
//       'vent' (hidden until the group fires, climbs out of a vent, runs `path`, then hunts)
const G = 0, HV = 1, SN = 2;
const groups = [], bots = [], vents = [];
function group(zones, list) {
  const g = groups.length; groups.push({ zones });
  for (const b of list) bots.push({ g, k: b[0], mode: b[1], home: b[2], to: b[3] || null, path: b[4] || null, open: b[1] === 'guard' || b[1] === 'strafe' });
  return g;
}
function ventGroup(vent, zones, n, path, kind = G) {
  vents.push(vent);
  const list = [];
  for (let i = 0; i < n; i++) { // side by side, each on its own track so they never walk inside one another
    const ox = i % 2 ? 0.6 : -0.6;
    list.push([kind, 'vent', [vent[0] + ox, vent[1] + (i > 1 ? 0.6 : 0), vent[2]], null, path.map((p) => [p[0] + ox, p[1], p[2]])]);
  }
  group(zones, list);
}
// home / to are [x, z, yHint]
// mid
group([[-10, 17, 10, 36]], [
  [G, 'peek', [-4.5, 27.75, 0], [-1.8, 27.75, 0]],
  [G, 'guard', [4.2, 31, 0]],
]);
group([[-10, 23, 10, 36], [-16, 17, -11, 36]], [[G, 'peek', [-11.8, 31.8, 0], [-11.8, 28.2, 0]]]);
group([[-10, 30, 10, 42]], [
  [G, 'hold', [-5.5, 37.75, 0]],
  [G, 'hold', [5.5, 37.75, 0]],
  [G, 'guard', [-6, 41.3, 0]],     // was a heavy: the door fight is the first big one, keep it fair for an aimbot
]);
group([[-10, 42, 10, 58]], [       // pit wakes once you are past the doors, not at them
  [G, 'guard', [-5, 52, -2]],
  [G, 'strafe', [-2.5, 51.5, -2], [4.5, 51.5, -2]],
  [G, 'guard', [6.5, 49, -2]],
]);
group([[-10, 50, 10, 74]], [
  [G, 'peek', [-5.5, 67.75, 0], [-2.8, 67.75, 0]],
  [G, 'guard', [7.5, 70, 0]],
  [G, 'guard', [8, 65, 3]],
  [G, 'guard', [0, 71, 0]],
]);
group([[-10, 50, 10, 74]], [[SN, 'guard', [7.5, 72.5, 3]]]); // sniper joins once you are in the pit
// west
group([[-30, 17, -11, 36]], [
  [G, 'peek', [-23.5, 26.75, 0], [-20.8, 26.75, 0]],
  [G, 'guard', [-16, 32, 0]],
  [G, 'guard', [-27, 34.5, 0]],
]);
group([[-28, 38, -13, 66]], [
  [G, 'peek', [-21, 51.75, -3], [-18.6, 51.75, -3]],
  [G, 'peek', [-21, 60.75, -3], [-23.4, 60.75, -3]],
  [G, 'guard', [-26.5, 56, -3]],
  [G, 'guard', [-15, 64, -3]],
  [HV, 'guard', [-20.5, 68.1, -2.25]],
]);
// east
group([[11, 17, 30, 34]], [
  [G, 'peek', [25.5, 26.75, 0], [22.8, 26.75, 0]],
  [G, 'guard', [15, 30, 0]],
]);
group([[11, 28, 30, 50]], [
  [G, 'hold', [14, 35.75, 0]],
  [G, 'hold', [25, 35.75, 0]],
  [G, 'guard', [15.5, 49.4, 0]],
  [G, 'strafe', [20.5, 46.8, 0], [28.5, 46.8, 0]],
]);
group([[11, 44, 30, 75]], [
  [G, 'peek', [14.5, 67.75, 1.5], [17.3, 67.75, 1.5]],
  [G, 'guard', [27, 61.5, 1.5]],
  [HV, 'guard', [25, 69.3, 1.5]],
]);
group([[11, 35, 30, 100], [4, 75, 30, 100]], [[SN, 'guard', [28, 98, 4.5]]]);
// site
group([[-30, 73, 4, 100], [-28, 67, -13, 75]], [[SN, 'guard', [-27, 97, 3.5]]]);
group([[-30, 66, -11, 80]], [
  [G, 'hold', [-26.5, 75.75, 0]],
  [G, 'hold', [-13.5, 75.75, 0]],
]);
group([[-30, 75, 4, 100]], [
  [HV, 'guard', [-11, 91.2, 0]],
  [G, 'peek', [-18.5, 85.75, 0], [-15.8, 85.75, 0]],
  [G, 'peek', [-6.5, 81.75, 0], [-3.6, 81.75, 0]],
]);
group([[4, 75, 30, 100], [-4, 80, 4, 96]], [
  [G, 'peek', [11.5, 87.75, 1.5], [14.2, 87.75, 1.5]],
  [G, 'guard', [21, 83.2, 1.5]],
  [HV, 'guard', [16, 95, 1.5]],
  [G, 'strafe', [21, 90.5, 1.5], [27.5, 90.5, 1.5]],
]);
// vents: flank ambushes that come up behind you after a checkpoint
ventGroup([0, 21, 0], [[-10, 56, 10, 74]], 2, [[0, 30, 0], [0, 39, 0]]);
ventGroup([-20, 21, 0], [[-28, 45, -13, 66]], 2, [[-20, 34, 0], [-20, 44, -3]]);
ventGroup([20.5, 21, 0], [[11, 50, 30, 75]], 2, [[19.5, 30, 0], [19.5, 37, 0]]);
ventGroup([-2, 96, 0], [[6, 76, 30, 100]], 2, [[-4, 88, 0], [4.5, 88, 1.5]]);
ventGroup([0, 62, 0], [[-30, 76, 4, 100]], 2, [[-2.5, 66, 0], [-2.5, 72, 0], [0, 77, 0]]);

module.exports = {
  map: { floor: FLOOR, boxes, ramps },
  area: { x1: -30, x2: 30, z1: 0, z2: 100 },
  a: { x: 0, y: 0, z: 5, yaw: 0 },
  b: { x: 18, y: 1.5, z: 90, r: 3.5 },
  vents, groups, bots, KINDS: { G, HV, SN },
};
