// Part 1 solver: walk to the vault wall legitimately, then hop over it with a
// 1.3-unit position update (the server only checks the endpoint of each step).
// usage: node solve/part1.mjs ws://host:port/ws
const url = process.argv[2] || 'ws://127.0.0.1:8080/ws';
const ws = new WebSocket(url);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let x = -12, z = 12;
const send = (o) => ws.send(JSON.stringify(o));

ws.onmessage = (e) => {
  const m = JSON.parse(e.data);
  if (m.t === 'flag') { console.log(m.flag); process.exit(0); }
  if (m.t === 'rubber') console.error('rubber', m);
};
ws.onopen = async () => {
  send({ t: 'hello' });
  const go = async (tx, tz, step = 1.0) => {
    while (Math.hypot(tx - x, tz - z) > 1e-6) {
      const d = Math.hypot(tx - x, tz - z), f = Math.min(step, d) / d;
      x += (tx - x) * f; z += (tz - z) * f;
      send({ t: 'pos', x, y: 0, z });
      await sleep(40);
    }
  };
  await go(-12, 19); await go(10.6, 19); await go(10.6, 13); // outside the vault's west wall
  await go(11.9, 13, 1.3);                                    // one hop: lands inside
  await sleep(1000); console.error('no flag?'); process.exit(1);
};
