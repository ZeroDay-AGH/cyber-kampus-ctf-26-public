# Vent Mission — writeup

- **Category:** misc · **Map:** Cafeteria vent (`map:vent-cafeteria`)
- **Flag:** `zeroday{gralem_15_lat_w_csa_rozumiesz}`

## Idea

A 3D browser FPS. Cross a semi-open, multi-level map from spawn to the beacon while a few dozen armed
impostors shoot at you. The server is authoritative — movement is budgeted and swept on the shared
map physics (no flying/teleport), shots are ray-checked against map + bot cylinders, and every bot
telegraphs a wind-up before firing. By hand it is meant to look impossible: standing in the open gets
you dropped in well under a second, and even a superhuman stationary player loses every time.

It is solvable only with an **aimbot** — but the aimbot is deliberately writable in an evening.

## The real work: the transport

Traffic is not plain JSON. `common/public/net.js` (shipped, comments stripped) shows the scheme:

- server → client frames are **binary**: the UTF-8 JSON XORed with a keystream from a small ARX
  `word(key, ctr, i)`; the counter increments per frame.
- the per-session **key** arrives in the one plain-JSON `init` frame.
- client → server `pos` / `shoot` stay JSON but carry a rising sequence `n` and a `mac`, so they
  can't be forged without the key and the algorithm.

Reimplement `encode` / `decode` / `mac` / `canon` (an evening in Node or Python), or reuse the page's
`window.SusNet` from a console hook.

## The aimbot

Mechanical once you can read the stream:

1. From each `s` snapshot, keep every bot's position (6 values each: id, x, y, z, state, ms-to-shot).
2. For each, test an eye→head line of sight (the client ships the map physics, `window.SusPhysics`).
3. Shoot the one whose wind-up ends soonest; aim for the head (an instant kill); lead by its velocity.
4. Walk a waypoint route to the beacon; back off a corner when several bots have you at once.

## Reference solvers

- `solve/part2_console.js` — paste into the DevTools console of a normal run; it auto-aims and fires,
  you keep WASD. Grabs the live socket, re-requests the key, decodes with the page's `SusNet`.
- `solve/part2_headless.mjs` — no browser; speaks the transport over a `ws` client.
- `solve/proxy_aimbot.mjs` — MITM proxy; watch the aimbot play in a real browser.

A working aimbot clears the field and reaches the beacon at near-full health; see the measurements in
`../../chall_ideas/sus-arena/writeup-notes/` for win rates and the no-aimbot baselines (all 0%).
