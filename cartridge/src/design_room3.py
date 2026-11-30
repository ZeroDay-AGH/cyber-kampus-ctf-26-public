"""Random search for the room 3 hall layout.

The frame is fixed: sealed spawn pocket (vent a), sealed exit pocket (vent z), and two
closets (vents b, c) that sit behind crates in 1-wide corridors, so those crates can only
be pushed out from inside the closet. The hall is randomised and every candidate is run
through the solver. A candidate is kept when:
  * it is solvable,
  * every push-optimal solution gives the same per-crate path hash (one flag key),
  * par is in a reasonable range.
Output: the best layouts, ready to paste into levels.py.
"""
import multiprocessing as mp
import random
import sys

import levels as L

FRAME = [
    "########################",
    "#@ a#########c####z  E##",
    "#   #########$####   ###",
    "############# ##########",
    "#######????????????#####",
    "#######????????????#####",
    "#######????????????#####",
    "#b $   ????????????#####",
    "#######????????????#####",
    "#######????????????#####",
    "#######????????????#####",
    "########################",
    "########################",
]
FORCED_FLOOR = {(13, 4), (7, 7)}  # corridor mouths


def make(seed):
    rnd = random.Random(seed)
    g = [list(r) for r in FRAME]
    cells = [(x, y) for y, r in enumerate(g) for x, ch in enumerate(r) if ch == "?"]
    p = rnd.uniform(0.18, 0.34)
    for x, y in cells:
        g[y][x] = "#" if (rnd.random() < p and (x, y) not in FORCED_FLOOR) else " "
    floor = [(x, y) for x, y in cells if g[y][x] == " "]
    # hall must be connected
    fs = set(floor)
    seen = {floor[0]}
    st = [floor[0]]
    while st:
        x, y = st.pop()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in fs and n not in seen:
                seen.add(n)
                st.append(n)
    if len(seen) != len(fs) or len(fs) < 40:
        return None
    # no target/crate in the corridor mouths
    choice = [c for c in floor if c not in FORCED_FLOOR]
    picks = rnd.sample(choice, 8)
    tw = picks[:4]
    for (x, y), ch in zip(tw, "abcz"):
        g[y][x] = ch
    crate = picks[4]
    g[crate[1]][crate[0]] = "$"
    for x, y in picks[5:8]:
        g[y][x] = "."
    return ["".join(r) for r in g]


def evaluate(seed):
    rows = make(seed)
    if rows is None:
        return None
    try:
        r = L.Room(rows)
        par, hs, sol = L.solve(r, max_pushes=60)
    except Exception:
        return None
    if par is None or len(hs) != 1 or par < 18:
        return None
    mv = L.player_moves(r, sol)
    return (par, mv.count("v"), seed, rows, mv)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    best = []
    with mp.Pool() as pool:
        for res in pool.imap_unordered(evaluate, range(start, start + n), chunksize=4):
            if res:
                best.append(res)
                print("found par", res[0], "vents", res[1], "seed", res[2], flush=True)
    best.sort(reverse=True)
    for par, nv, seed, rows, mv in best[:8]:
        print(f"\n# par {par} vents {nv} seed {seed} keys {mv}")
        for row in rows:
            print(f'    "{row}",')
