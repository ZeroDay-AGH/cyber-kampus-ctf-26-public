# amongusini — writeup

- **Category:** misc · **Map:** Storage (`map:sto-fuel`)
- **Flag:** `zeroday{pyk_pyk_pyk_no_i_masz_bana}`

## Idea

A 3D browser game. You spawn in a room with a sealed vault — four walls, no door. The client sends
your position to the server as `{t:"pos", x, y, z}`; the server rejects a move only if the **step is
too long** or an **endpoint lands inside a wall**. It never checks the path *between* two endpoints.

The walls are thin (a 0.5-unit wall + 0.3 player radius = a ~1.1-unit blocked band) and the per-step
limit is 1.5 units. So a single legal-length step can start on one side of a wall and *end* on the
other — the server sees both endpoints in free space and accepts it. Land that endpoint inside the
vault rectangle and the server sends the flag.

## Solve (intended, by hand)

1. Walk up to the vault's outer wall normally.
2. Intercept the outgoing `pos` WebSocket frame (e.g. Burp's WebSocket intercept) and edit it so one
   step jumps ~1.3 units straight through the wall — a legal length, endpoint inside the vault.
3. The server accepts the endpoint and returns `{t:"flag", flag}`. (Its `ack` reconciles your avatar
   onto the claimed spot, so the hop is visible on screen.)

## Automated

```
node solve/part1.mjs ws://<host>/ws
```

Walks to the wall and sends the one over-the-wall step; prints the flag.

## Fix

Sweep the segment between the previous accepted position and the new one (substep collision), not
just the endpoint.
