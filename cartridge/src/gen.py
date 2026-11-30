"""Endless generated levels (level index 3 and up), Python mirror of gen_level in the ROM.

The ROM picks a room template, drops crates on random floor cells (those cells become the
targets), puts the player on a random free floor cell, checks that the exit is reachable,
then walks the player at random and sometimes PULLS the crate behind them. Undoing that
walk is a valid solution, so every generated level is solvable by construction. If 400
extra steps still leave every crate on its target, the whole placement is redone.

This file must stay bit-for-bit in sync with gen_level/flood/exit_ok in game.py;
build.py checks parity by emulating the ROM.
"""
from collections import deque

M = 0xFFFFFFFF
W = 24
FLOOR, WALL, TARGET, EXIT, VENT, VOID = range(6)
CRATE = 0x40
CODE = {" ": 0, "#": 1, "_": 2, "E": 3}   # 2-bit template cell codes
TMAP = [FLOOR, WALL, VOID, EXIT]          # code -> tile
FIRST = 3                                 # level index of the first generated level

TEMPLATES = [
    ("CAFETERIA", [
        "________________________",
        "__####################__",
        "__#                  #__",
        "__#  #     ##     #  #__",
        "__#                  #__",
        "__#     #      #     E__",
        "__#                  #__",
        "__#  #     ##     #  #__",
        "__#                  #__",
        "__####################__",
        "________________________",
    ]),
    ("WEAPONS", [
        "________________________",
        "___##########___________",
        "___#        #___________",
        "___#  #     ##########__",
        "___#                 #__",
        "___#    #    #       E__",
        "___#            #    #__",
        "___######        #   #__",
        "________#            #__",
        "________##############__",
        "________________________",
    ]),
    ("O2", [
        "________________________",
        "_######################_",
        "_#         ##         #_",
        "_#  #      ##      #  #_",
        "_#                    #_",
        "_#     #        #     E_",
        "_#         ##         #_",
        "_#  #      ##      #  #_",
        "_#         ##         #_",
        "_######################_",
        "________________________",
    ]),
    ("NAVIGATION", [
        "________________________",
        "____################____",
        "____#              #____",
        "____#  ##########  #____",
        "____#  #________#  #____",
        "____#  #________#  E____",
        "____#  ##########  #____",
        "____#              #____",
        "____################____",
        "________________________",
    ]),
    ("SHIELDS", [
        "________________________",
        "_______##########_______",
        "_______#        #_______",
        "___#####   ##   #####___",
        "___#                #___",
        "___#   #        #   E___",
        "___#                #___",
        "___#####   ##   #####___",
        "_______#        #_______",
        "_______##########_______",
        "________________________",
    ]),
    ("ADMIN", [
        "________________________",
        "__####################__",
        "__#      #           #__",
        "__#      #   ####    #__",
        "__#                  #__",
        "__####      #        E__",
        "__#         #   #    #__",
        "__#    ##            #__",
        "__####################__",
        "________________________",
    ]),
]


def pack(rows):
    cells = [CODE[ch] for row in rows for ch in row]
    out = bytearray((len(cells) + 3) // 4)
    for i, c in enumerate(cells):
        out[i >> 2] |= c << ((i & 3) * 2)
    return bytes(out)


def check_templates():
    for title, rows in TEMPLATES:
        assert all(len(r) == W for r in rows) and len(rows) <= 13, title
        assert len(title) <= 26, title
        H = len(rows)
        cells = "".join(rows)
        assert cells.count("E") == 1, title
        e = cells.index("E")
        ex, ey = e % W, e // W
        assert 0 < ex < W - 1 and 0 < ey < H - 1, f"{title}: exit on the array edge"
        floor = {i for i, ch in enumerate(cells) if ch == " "}
        for i in floor:   # floor must be enclosed by walls
            x, y = i % W, i // W
            assert 0 < x < W - 1 and 0 < y < H - 1, title
            for n in (i - 1, i + 1, i - W, i + W):
                assert cells[n] in " #E", f"{title}: floor next to void at {i}"
        assert any(n in floor for n in (e - 1, e + 1, e - W, e + W)), title
        seen, st = {min(floor)}, [min(floor)]
        while st:
            i = st.pop()
            for n in (i - 1, i + 1, i - W, i + W):
                if n in floor and n not in seen:
                    seen.add(n); st.append(n)
        assert seen == floor, f"{title}: floor not connected"


class Rng:
    def __init__(self, seed):
        self.s = seed & M

    def __call__(self):
        self.s = (self.s * 1664525 + 1013904223) & M
        return self.s >> 16


def walkable(t):
    return t == FLOOR or t == TARGET          # exact compare: crate cells carry bit 0x40


def flood(g, p, N):
    vis = [0] * N
    vis[p] = 1
    st = [p]
    while st:
        c = st.pop()
        for o in (-W, -1, W, 1):              # same order as the dh/dv tables
            n = (c + o) & 0xFFFF
            if not vis[n] and walkable(g[n]):
                vis[n] = 1
                st.append(n)
    return vis


def exit_ok(g, vis, N):
    r = 0
    for i in range(N):
        if g[i] == EXIT:
            r |= vis[i - 1] | vis[i + 1] | vis[i - W] | vis[i + W]
    return r


def all_done(g, crates):
    return all((g[c] & 0x0F) == TARGET for c in crates)


def generate(level):
    """-> dict(title, H, grid (start), crates, player, solved_player, log)"""
    n = level - FIRST
    rnd = Rng((n * 0x9E3779B1) ^ 0x5EEDC0DE)
    title, rows = TEMPLATES[rnd() % len(TEMPLATES)]
    H = len(rows)
    N = W * H
    K = min(n // 6, 2) + 2
    base = [TMAP[CODE[ch]] for row in rows for ch in row]
    while True:                                   # g_retry
        g = list(base)
        crates = []
        for _ in range(K):
            while True:
                c = rnd() % N
                if g[c] == FLOOR:
                    break
            g[c] = TARGET | CRATE
            crates.append(c)
        while True:
            p = rnd() % N
            if g[p] == FLOOR:
                break
        if not exit_ok(g, flood(g, p, N), N):
            continue
        p0 = p
        steps = 24 + 8 * K + min(n, 32)
        s, log = 0, []
        D = (-W, -1, W, 1)
        while True:
            if s >= steps:
                if not all_done(g, crates):
                    return dict(title=title, H=H, grid=g, crates=crates, player=p,
                                solved_player=p0, log=log)
                if s >= steps + 400:              # still solved: start over
                    break
            s += 1
            d = rnd() & 3
            np = (p + D[d]) & 0xFFFF
            if not walkable(g[np]):
                continue
            back = (p - D[d]) & 0xFFFF
            if g[back] & CRATE and rnd() & 1:
                crates[crates.index(back)] = p
                g[back] &= 0xFF ^ CRATE
                g[p] |= CRATE
            log.append(d)
            p = np


def solution(level):
    """Keys that clear a generated level: undo the random walk, then walk to the exit."""
    lv = generate(level)
    keys = "".join("wasd"[(d + 2) % 4] for d in reversed(lv["log"]))
    g = [t & 0x0F for t in lv["grid"]]          # crates are back on their targets now
    blocked = set(i for i, t in enumerate(lv["grid"]) if t & 0x0F == TARGET)
    N = W * lv["H"]
    exit_ = g.index(EXIT)
    src = lv["solved_player"]
    prev = {src: None}
    q = deque([src])
    while q:
        c = q.popleft()
        for o, k in zip((-W, -1, W, 1), "wasd"):
            n = c + o
            if n == exit_:
                path = [k]
                while prev[c]:
                    c, kk = prev[c]
                    path.append(kk)
                return keys + "".join(reversed(path))
            if 0 <= n < N and n not in prev and g[n] in (FLOOR, TARGET) and n not in blocked:
                prev[n] = (c, k)
                q.append(n)
    raise AssertionError(f"level {level}: exit unreachable")


if __name__ == "__main__":
    check_templates()
    for lv in range(FIRST, FIRST + 8):
        g = generate(lv)
        print(lv + 1, g["title"], "crates", len(g["crates"]), "walk", len(g["log"]),
              "keys", len(solution(lv)))
