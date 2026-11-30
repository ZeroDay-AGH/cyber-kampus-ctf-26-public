"""Chest loot: xorshift32 PRNG, one step per chest opened (Z key, any room).

A chest drops the FlagToken when the new PRNG state is below THRESHOLD (0.001%) and the
chest number is above GUARD (never in the first 100 chests). The flag key is derived from
(state, chest number) at that first eligible drop.

SEED was picked with find_seed(): it has a "hit" before chest 100 (blocked by the guard,
so ignoring the guard gives the wrong key) and a first real drop far enough out that
grinding by hand is not an option.
"""
M = 0xFFFFFFFF
THRESHOLD = 42950          # ceil(2**32 / 100000) -> 0.001 %
GUARD = 100
SEED = 0x47657FC1          # find_seed(): early hit at chest 64, first drop at chest 211302

LOOT = [
    "spare wires", "half a fuel can", "asteroid dust", "a crumpled keycard",
    "a medbay sticker", "a single sock (sus)", "nothing. just air.", "an empty O2 filter",
]


def step(s):
    s ^= (s << 13) & M
    s ^= s >> 17
    s ^= (s << 5) & M
    return s


def first_drop(seed, limit=5_000_000):
    """-> (early hits at chest <= GUARD, chest number of the drop, state before, state at drop)"""
    s, early = seed, []
    for n in range(1, limit + 1):
        prev, s = s, step(s)
        if s < THRESHOLD:
            if n <= GUARD:
                early.append(n)
            else:
                return early, n, prev, s
    raise ValueError("no drop")


def find_seed(lo=200_000, hi=350_000):
    import random

    rnd = random.Random(0xF1A670CE)
    while True:
        seed = rnd.getrandbits(32) or 1
        s, early = seed, []
        for n in range(1, GUARD + 1):
            s = step(s)
            if s < THRESHOLD:
                early.append(n)
        if not early or not 20 <= early[0] <= 95:
            continue
        _, n, _, _ = first_drop(seed)
        if lo <= n <= hi:
            return seed


if __name__ == "__main__":
    seed = find_seed()
    print(hex(seed), first_drop(seed)[:2])
