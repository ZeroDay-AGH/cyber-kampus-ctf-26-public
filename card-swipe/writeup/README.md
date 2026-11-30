# Card Swipe — writeup

## Overview

The page recreates the "Swipe Card" task from Among Us. The player takes the card out of the
wallet and drags it through the reader. Two requests are involved:

1. `POST /api/swipe/start` when the card is grabbed. Returns `{"attempt": "<token>"}`.
2. `POST /api/swipe` when the card is released, with `{"attempt": ..., "points": [{"x": ..., "t": ...}, ...]}`.
   `x` goes from 0 to 600 (reader units), `t` is in ms since the card was grabbed.

The server checks the points in this order:

| Check | Response `msg` |
|-------|----------------|
| fewer than 20 points | Not enough reads. Try again. (shown on the page as "Too fast") |
| more than 1000 points | Too many reads. Try again. (shown on the page as "Too slow") |
| malformed points, `x[0] > 40`, `x[-1] < 560`, x goes back, t not strictly increasing | Bad read. Try again. |
| `t[-1] - t[0] < 600` | Too fast. Try again. |
| `t[-1] - t[0] > 650` | Too slow. Try again. |
| any segment speed `dx/dt` is 5% or more off the mean speed | Uneven swipe. Try again. |

An invalid or expired (older than 60 s) token gives `Card expired. Grab it again.`

## Solution

1. Swipe a few times by hand and read the messages. "Too fast" and "Too slow" narrow down the
   timing window, "Uneven swipe" plus the "steady pace" hint point at constant speed.
2. Open DevTools → Network and look at the `/api/swipe` request: a token from `/api/swipe/start`
   and a list of `{x, t}` points from 0 to 600.
3. Get a fresh token and send evenly spaced points: same `dx` and same `dt` between every pair,
   at least 20 points, total time between 600 and 650 ms.

See solve.py
