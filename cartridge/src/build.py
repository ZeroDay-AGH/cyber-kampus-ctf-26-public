"""Build cartridge.pdf: assemble both ROMs, encrypt room 3, verify by emulation, write the PDF.

usage: python3 build.py [out.pdf]
"""
import os
import sys

import cartcrypto as CC
import game
import gen as GEN
import loot
import levels as LV
import pdfgen
import vmspec
from vm import VM
from vmspec import CRATE

HERE = os.path.dirname(os.path.abspath(__file__))
OPSEED = 0xCA27


def solve_rooms():
    sols = []
    for i, rows in enumerate(LV.ROOMS):
        r = LV.Room(rows)
        par, hs, sol = LV.solve(r, track_hashes=False)
        assert par is not None, f"room {i + 1} unsolvable"
        sols.append((r, par, hs, sol, LV.player_moves(r, sol)))
    p_nv, _, _ = LV.solve(sols[2][0], use_vents=False, track_hashes=False)
    assert p_nv is None, "room 3 must be impossible without vents"
    return sols


def token_key():
    early, n, prev, s = loot.first_drop(loot.SEED)
    assert early and early[0] <= loot.GUARD, "seed must have a guarded early hit"
    return early, n, prev, s


def build_release(flag, sols):
    early, n, prev, s = token_key()
    k1, k2 = CC.derive_key([(s, n)])
    ct = bytes(a ^ b for a, b in zip(flag, CC.flag_stream(k1, k2, len(flag))))
    opmap = vmspec.opmap_release(OPSEED)
    rom, lab = game.build_rom(opmap, flag=flag, par3=sols[2][1])
    rom = bytearray(rom)
    rom[lab["flag_ct"]:lab["flag_ct"] + len(flag)] = ct
    plain = bytes(rom)
    st, e = lab["enc_start"], lab["enc_end"]
    assert not st <= lab["flag_ct"] < e, "flag must be reachable before room 3 is decrypted"
    ks = CC.region_stream(game.solved_grid_checksum(LV.ROOM2), e - st)
    rom[st:e] = bytes(a ^ b for a, b in zip(rom[st:e], ks))
    return bytes(rom), plain, opmap, lab


def poke(vm, addr, v, n=4):
    vm.M[addr:addr + n] = (v & ((1 << (8 * n)) - 1)).to_bytes(n, "little")


def peek(vm, addr, n=4):
    return int.from_bytes(vm.M[addr:addr + n], "little")


def ram_board(vm):
    N = vm.M[game.V_W] * vm.M[game.V_H]
    crates = [peek(vm, game.CR + 2 * j, 2) for j in range(vm.M[game.V_NCR])]
    return list(vm.M[game.GRID:game.GRID + N]), crates, peek(vm, game.V_PX, 2)


def sim(level):
    """Play gen.solution() on gen.generate() in plain Python; True if it clears the level."""
    lv = GEN.generate(level)
    g, crates, p = list(lv["grid"]), list(lv["crates"]), lv["player"]
    D = {"w": -GEN.W, "a": -1, "s": GEN.W, "d": 1}
    for k in GEN.solution(level):
        o = D[k]
        t = g[p + o]
        if t & 0x0F in (GEN.WALL, GEN.VOID):
            return False
        if t & 0x0F == GEN.EXIT:
            return GEN.all_done(g, crates)
        if t & CRATE:
            q = p + o + o
            if g[q] & CRATE or g[q] & 0x0F in (GEN.WALL, GEN.EXIT, GEN.VOID):
                return False
            crates[crates.index(p + o)] = q
            g[p + o] &= 0xFF ^ CRATE
            g[q] |= CRATE
        p += o
    return False


def verify(rom, opmap, flag, sols):
    early, n, prev, s = token_key()
    k1, k2, k3 = (x[4] for x in sols)
    scr = lambda: vm.screen()[1]

    # 1. handmade levels: chest locked until clear, opened exactly once per level
    vm = VM(rom, opmap); vm.run()
    vm.press("z")
    assert "locked" in scr()[2] and peek(vm, game.V_CHESTS) == 0, scr()
    for i, keys in enumerate((k1, k2, k3), 1):
        vm.press(keys)
        assert vm.M[game.V_STATE] == 1 and "LEVEL CLEAR" in scr()[0], scr()
        assert b"C" in bytes(vm.M[game.FB:game.FB + 312]), "reward chest not drawn"
        vm.press("z")
        assert scr()[2].startswith(f"CHEST {i:07d}: "), scr()
        vm.press("z")
        assert "already looted" in scr()[2] and peek(vm, game.V_CHESTS) == i, scr()
        vm.press("x")
    assert "ELECTRICAL" not in scr()[0] and f"LEVEL {GEN.FIRST + 1:06d}" in scr()[0], scr()

    # 2. generated levels: ROM == gen.py, and the reverse-walk solution clears them
    for lv in range(GEN.FIRST, GEN.FIRST + 6):
        exp = GEN.generate(lv)
        assert ram_board(vm) == (exp["grid"], exp["crates"], exp["player"]), f"level {lv + 1} differs"
        assert exp["title"] in scr()[0] and vm.M[game.V_STATE] == 0
        vm.press(GEN.solution(lv))
        assert vm.M[game.V_STATE] == 1, (lv, scr())
        vm.press("zx")
    assert peek(vm, game.V_CHESTS) == 9
    # 3. more levels, by jumping the level counter: parity in the ROM, solvability in Python
    far = list(range(GEN.FIRST + 6, GEN.FIRST + 60)) + [500, 4096, 99999, 211301, 1 << 20]
    for lv in far:
        poke(vm, game.V_LEVEL, lv); vm.M[game.V_STATE] = 0
        vm.press("r")
        exp = GEN.generate(lv)
        assert ram_board(vm) == (exp["grid"], exp["crates"], exp["player"]), f"level {lv + 1} differs"
        assert not GEN.all_done(exp["grid"], exp["crates"]), f"level {lv + 1} starts solved"
    bad = [lv for lv in range(GEN.FIRST, GEN.FIRST + 2000) if not sim(lv)]
    assert not bad, f"unsolvable generated levels: {bad[:10]}"
    print(f"[+] generated levels: ROM matches gen.py on {6 + len(far)} levels, "
          f"6 played through in the ROM, 2000 solved in Python")

    # 4. chests 1..100 (open each through the level-clear state): early roll ignored
    vm = VM(rom, opmap); vm.run()
    for _ in range(loot.GUARD):
        vm.M[game.V_STATE] = 1; vm.M[game.V_READY] = 1
        vm.press("z")
    py = loot.SEED
    for _ in range(loot.GUARD):
        py = loot.step(py)
    assert vm.M[game.V_STATE] != 2 and scr()[2].startswith(f"CHEST {loot.GUARD:07d}: "), scr()
    assert peek(vm, game.V_RNG) == py, "VM PRNG != loot.py"

    # 5. the real drop (jump the counters there instead of clearing ~200k levels)
    vm = VM(rom, opmap); vm.run()
    poke(vm, game.V_CHESTS, n - 1); poke(vm, game.V_RNG, prev)
    vm.M[game.V_STATE] = 1; vm.M[game.V_READY] = 1
    vm.press("z")
    assert "FLAGTOKEN" in scr()[0] and scr()[2].rstrip().encode() == flag, scr()
    vm.press("zwasdx")
    assert scr()[2].rstrip().encode() == flag, "flag must stay on screen"
    print(f"[+] FlagToken drops at chest #{n} (early hit at #{early[0]} is guarded):", flag.decode())

    # 6. the early hit with the guard bypassed decrypts garbage
    vm = VM(rom, opmap); vm.run()
    s_e = loot.SEED
    for _ in range(early[0] - 1):
        s_e = loot.step(s_e)
    poke(vm, game.V_CHESTS, 500); poke(vm, game.V_RNG, s_e)
    vm.M[game.V_STATE] = 1; vm.M[game.V_READY] = 1
    vm.press("z")
    assert "FLAGTOKEN" in scr()[0] and flag not in scr()[2].encode(), scr()


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "challenge", "cartridge.pdf")
    flag = open(os.path.join(HERE, "flag.txt")).read().strip().encode()
    assert len(flag) <= vmspec.SCOLS
    sols = solve_rooms()
    for i, (r, par, hs, sol, keys) in enumerate(sols, 1):
        print(f"[+] room {i}: optimal pushes {par}, keypresses {len(keys)}")
    rom, plain, opmap, lab = build_release(flag, sols)
    verify(rom, opmap, flag, sols)
    dev_rom, dev_lab = game.build_rom(vmspec.opmap_dev(), dev=True)
    vm = VM(dev_rom, vmspec.opmap_dev()); vm.run()
    vm.press(sols[0][4] + "x" + sols[1][4] + "x")
    assert "UNDER CONSTRUCTION" in vm.screen()[1][0]
    print(f"[+] ROM sizes: release {len(rom)} B (encrypted {lab['enc_start']:#x}-{lab['enc_end']:#x}),"
          f" dev {len(dev_rom)} B")
    pdfgen.write_pdf(out, dev_rom=dev_rom, rom=rom, opmap=opmap)
    print("[+] wrote", os.path.relpath(out))


if __name__ == "__main__":
    main()
