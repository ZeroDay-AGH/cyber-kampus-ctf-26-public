"""Room definitions and the push-optimal solver used to prove room 3 is fair.

Legend (design notation, not the ROM encoding):
  #  wall          _  void (outside the room, drawn blank, blocks like a wall)
     floor         .  target
  $  crate         *  crate on target
  @  player start  +  player start on target
  E  exit (locked until every crate sits on a target)
  a-z  vent tile; each letter appears exactly twice and the two tiles are linked.
       Vents look like plain floor on screen. Pressing 'v' on one moves the player
       to its twin, if no crate stands on the twin.
"""

ROOM1 = [
    "________________________",
    "____################____",
    "____#     #        #____",
    "____# @ $    .     #____",
    "____#     #       E#____",
    "____################____",
    "________________________",
]

ROOM2 = [
    "________________________",
    "_____########___________",
    "_____#  #   ###_________",
    "_____#  $ $   #_________",
    "_____# #  ##  #_________",
    "_____#  ..#   ####______",
    "_____## .$  @    E#_____",
    "______#   ####  ##______",
    "______#####__####_______",
]

# Room 3: "ELECTRICAL". The player spawns sealed in, the crates and the exit are in
# separate sealed areas. Only vents connect them.
ROOM3 = [
    "########################",
    "#@ a#########c####z  E##",
    "#   #########$####   ###",
    "############# ##########",
    "#######   c        #####",
    "######## .#     z  #####",
    "#######   $  #     #####",
    "#b $       ##   #a######",
    "######## #  ##     #####",
    "######### b#. . # ######",
    "########  ##  ##   #####",
    "########################",
    "########################",
]

ROOMS = [ROOM1, ROOM2, ROOM3]
DIRS = [(0, -1), (-1, 0), (0, 1), (1, 0)]  # 0=up(w) 1=left(a) 2=down(s) 3=right(d)
DIRCH = "wasd"


class Room:
    def __init__(self, rows):
        self.H = len(rows)
        self.W = max(len(r) for r in rows)
        rows = [r.ljust(self.W, "_") for r in rows]
        self.rows = rows
        self.walls = set()
        self.void = set()
        self.targets = set()
        self.crates = []  # ordered: crate id = index, row-major
        self.start = None
        self.exit = None
        vents = {}
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                c = y * self.W + x
                if ch == "#":
                    self.walls.add(c)
                elif ch == "_":
                    self.void.add(c)
                elif ch in ".*+":
                    self.targets.add(c)
                if ch in "$*":
                    self.crates.append(c)
                if ch in "@+":
                    self.start = c
                if ch == "E":
                    self.exit = c
                if ch.isalpha() and ch.islower():
                    vents.setdefault(ch, []).append(c)
        self.vents = {}
        self.vent_pairs = []
        for k, v in sorted(vents.items()):
            assert len(v) == 2, f"vent {k} must appear twice"
            self.vents[v[0]] = v[1]
            self.vents[v[1]] = v[0]
            self.vent_pairs.append(tuple(v))
        assert self.start is not None and self.exit is not None
        assert len(self.crates) == len(self.targets), (len(self.crates), len(self.targets))

    def blocked(self, c):
        return c in self.walls or c in self.void or c == self.exit

    def xy(self, c):
        return c % self.W, c // self.W


# --- path hash, must match the VM implementation in game.py -------------------
M32 = 0xFFFFFFFF


def rotl(v, r):
    return ((v << r) | (v >> (32 - r))) & M32


def lanes_init(i):
    return ((0x811C9DC5 ^ (i * 0x01010101)) & M32, (0x5EED0000 + i * 0x9E37) & M32)


def lanes_push(l1, l2, pos, d):
    v = (pos << 2) | d
    l1 = ((l1 ^ v) * 0x01000193) & M32
    l2 = (rotl((l2 + v * 0x85EBCA6B) & M32, 13) * 5 + 0xE6546B64) & M32
    return l1, l2


# --- solver -------------------------------------------------------------------
def reach(room, p, crates, use_vents=True):
    """Cells the player can reach from p without pushing."""
    seen = {p}
    stack = [p]
    W = room.W
    while stack:
        c = stack.pop()
        nbrs = [c - W, c - 1, c + W, c + 1]
        if use_vents and c in room.vents:
            nbrs.append(room.vents[c])
        for n in nbrs:
            if n in seen or room.blocked(n) or n in crates:
                continue
            seen.add(n)
            stack.append(n)
    return seen


def solve(room, use_vents=True, max_pushes=200, track_hashes=True, verbose=False):
    """Breadth-first over push count. Returns (par, set of hash tuples, one solution).

    The hash tuple is ((l1,l2) per crate id) at the goal; a set of size 1 means every
    push-optimal solution derives the same flag key."""
    W = room.W
    n = len(room.crates)
    init_h = tuple(lanes_init(i) for i in range(n))
    start_cr = tuple(room.crates)
    r0 = reach(room, room.start, set(start_cr), use_vents)
    s0 = (min(r0), start_cr)
    layer = {s0: ({init_h} if track_hashes else {None}, [])}
    visited = {s0}
    exit_nbrs = {room.exit - W, room.exit - 1, room.exit + W, room.exit + 1}
    for depth in range(max_pushes + 1):
        goals = []
        for (pc, cr), (hs, path) in layer.items():
            if all(c in room.targets for c in cr):
                rs = reach(room, pc, set(cr), use_vents)
                if rs & exit_nbrs:
                    goals.append((hs, path))
        if goals:
            allh = set()
            for hs, _ in goals:
                allh |= hs
            return depth, allh, goals[0][1]
        nxt = {}
        for (pc, cr), (hs, path) in layer.items():
            crs = set(cr)
            rs = reach(room, pc, crs, use_vents)
            for i, c in enumerate(cr):
                for d, (dx, dy) in enumerate(DIRS):
                    off = dx + dy * W
                    behind = c - off
                    dest = c + off
                    if behind not in rs:
                        continue
                    if room.blocked(dest) or dest in crs:
                        continue
                    ncr = list(cr)
                    ncr[i] = dest
                    ncr = tuple(ncr)
                    nrs = reach(room, c, set(ncr), use_vents)
                    key = (min(nrs), ncr)
                    if key in visited and key not in nxt:
                        continue
                    if track_hashes:
                        nhs = set()
                        for h in hs:
                            l = list(h)
                            l[i] = lanes_push(*l[i], c, d)
                            nhs.add(tuple(l))
                    else:
                        nhs = {None}
                    if key in nxt:
                        nxt[key][0].update(nhs)
                    else:
                        nxt[key] = (nhs, path + [(i, c, d)])
        for k in nxt:
            visited.add(k)
        layer = nxt
        if verbose:
            print("depth", depth + 1, "states", len(layer))
        if not layer:
            return None, set(), None
    return None, set(), None


def player_moves(room, solution):
    """Expand a push list into a full keypress string (w/a/s/d/v)."""
    W = room.W
    p = room.start
    crates = list(room.crates)
    keys = []
    for i, c, d in solution:
        dx, dy = DIRS[d]
        off = dx + dy * W
        goal = c - off
        # BFS over walk + vent moves to reach `goal`
        crs = set(crates)
        prev = {p: None}
        q = [p]
        while q:
            cur = q.pop(0)
            if cur == goal:
                break
            opts = [(cur - W, "w"), (cur - 1, "a"), (cur + W, "s"), (cur + 1, "d")]
            if cur in room.vents:
                opts.append((room.vents[cur], "v"))
            for nb, k in opts:
                if nb in prev or room.blocked(nb) or nb in crs:
                    continue
                prev[nb] = (cur, k)
                q.append(nb)
        assert goal in prev, "unreachable push position"
        seq = []
        cur = goal
        while prev[cur] is not None:
            cur, k = prev[cur]
            seq.append(k)
        keys.extend(reversed(seq))
        keys.append(DIRCH[d])
        crates[i] = c + off
        p = c
    # walk to the exit
    crs = set(crates)
    prev = {p: None}
    q = [p]
    found = None
    while q:
        cur = q.pop(0)
        opts = [(cur - W, "w"), (cur - 1, "a"), (cur + W, "s"), (cur + 1, "d")]
        if cur in room.vents:
            opts.append((room.vents[cur], "v"))
        for nb, k in opts:
            if nb == room.exit:
                found = (cur, k)
                break
            if nb in prev or room.blocked(nb) or nb in crs:
                continue
            prev[nb] = (cur, k)
            q.append(nb)
        if found:
            break
    assert found
    seq = [found[1]]
    cur = found[0]
    while prev[cur] is not None:
        cur, k = prev[cur]
        seq.append(k)
    keys.extend(reversed(seq))
    return "".join(keys)


if __name__ == "__main__":
    import sys

    for idx, rows in enumerate(ROOMS, 1):
        r = Room(rows)
        print(f"== room {idx}: {r.W}x{r.H}, crates={len(r.crates)}, vents={len(r.vent_pairs)}")
        par, hs, sol = solve(r, track_hashes=(idx == 3))
        print("  par (pushes):", par, " distinct keys:", len(hs))
        if sol:
            print("  keys:", player_moves(r, sol))
        if idx == 3:
            p2, _, _ = solve(r, use_vents=False, track_hashes=False)
            print("  without vents:", p2)
