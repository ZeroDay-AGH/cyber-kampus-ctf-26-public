"""The cartridge program: a Sokoban engine written for CART-8.

build_rom(dev=False) returns the release ROM: rooms 1-2 in plain bytecode, and a region
(room 3 + its vent and win hooks) encrypted with a keystream that the room 2 completion
hook derives from the solved room 2 grid.

Levels 1-3 are the handmade rooms; from level 4 on the ROM generates levels forever
(gen_level, mirrored in gen.py). The generator also lives in the encrypted region.

The flag is loot: every cleared level unlocks one reward chest, opened once with Z (see
loot.py). The first chest after #100 whose PRNG roll is below 0.001 % drops the
FlagToken, and the flag is decrypted with a key derived from that chest's PRNG state and
number.

STATE: 0 playing, 1 level clear (Z opens the chest once, other keys: next level),
       2 FlagToken claimed (frozen)
"""
import gen as GEN
import levels as LV
import loot
from asm import Asm
from vmspec import (COLS, CRATE, FB, ROWS, SCOLS, ST, SYS_FLUSH, SYS_WAIT, T_EXIT, T_TARGET,
                    T_VENT, T_VOID, T_WALL)
import cartcrypto as CC

# RAM map (ROM may use 0x0000-0x1fff)
V_STATE, V_W, V_H, V_NCR = 0x2000, 0x2001, 0x2002, 0x2003
V_PX, V_NV, V_DONE = 0x2004, 0x2006, 0x2007
V_PUSH, V_PAR, V_HK, V_HW = 0x2008, 0x200A, 0x200C, 0x200E
V_DESC, V_VENTS, V_N, V_TITLE = 0x2010, 0x2012, 0x2014, 0x2016
V_CHESTS, V_RNG = 0x2018, 0x201C      # u32 chests opened, u32 xorshift state
V_LEVEL = 0x2020                      # u32 level index (0-based)
V_READY = 0x2024                      # u8 reward chest of this level not opened yet
V_G = 0x2028                          # u32 level generator LCG state
CR, GRID = 0x2040, 0x2100
VIS, STK = 0x2800, 0x2A00             # flood fill: visited bytes, stack of u16 cells

GRID_KEYS = [0x5A, 0xC3, 0x9E]

TITLES = ["STORAGE", "LOWER ENGINE", "ELECTRICAL"]

DEV_ROOM3 = [
    "________________________",
    "________________________",
    "______############______",
    "______#          #______",
    "______#    @     #______",
    "______#          #______",
    "______############______",
    "________________________",
]


def tile_of(ch):
    if ch == "#":
        return T_WALL
    if ch == "_":
        return T_VOID
    if ch in ".*+":
        return T_TARGET
    if ch == "E":
        return T_EXIT
    if ch.isalpha() and ch.islower():
        return T_VENT
    return 0


def room_tiles(rows):
    r = LV.Room(rows)
    return r, [tile_of(ch) for row in r.rows for ch in row]


def emit_room(a, name, rows, title, gk, par, hk, hw):
    if rows is DEV_ROOM3:
        # stub: no crates or exit; draw the text as walls
        W, H = 24, len(rows)
        tiles = [T_VOID if ch == "_" else (T_WALL if ch != " " and ch != "@" else 0)
                 for row in rows for ch in row]
        start = next(i for i, ch in enumerate("".join(rows)) if ch == "@")
        crates, pairs = [], []
    else:
        r, tiles = room_tiles(rows)
        W, H, start, crates, pairs = r.W, r.H, r.start, r.crates, r.vent_pairs
    assert W == COLS and H <= ROWS
    enc = bytes((t ^ ((gk + i * 7) & 0xFF)) for i, t in enumerate(tiles))
    a.label(name)
    a.raw([W, H]); a.dw(name + "_g"); a.dw(start); a.raw([len(crates), len(pairs)])
    a.dw(name + "_c"); a.dw(name + "_v"); a.dw(par); a.dw(hk); a.dw(hw); a.dw(name + "_t")
    a.raw([gk, 0])
    a.label(name + "_g"); a.raw(enc)
    a.label(name + "_c"); a.dw(*crates) if crates else None
    a.label(name + "_v")
    for p, q in pairs:
        a.dw(p, q)
    a.label(name + "_t"); a.asciz(title)


def solved_grid_checksum(rows):
    """Checksum the room 2 hook computes over GRID once every crate is on a target."""
    r, tiles = room_tiles(rows)
    g = list(tiles)
    for t in r.targets:
        g[t] |= CRATE
    c = 0x01234567
    for v in g:
        c = (c * 33 + v) & 0xFFFFFFFF
    return c


def build_rom(opmap, dev=False, flag=b"", par3=0, chests0=0):
    """chests0: starting chest counter, only for testing the drop in a real viewer"""
    a = Asm()
    K = a.var()

    # ------------------------------------------------------------------ main
    a.label("entry")
    if not dev:
        a.push(loot.SEED); a.std(V_RNG)
        a.push(chests0); a.std(V_CHESTS)
    a.push(0); a.std(V_LEVEL)
    a.CALL("load_room")
    a.label("main")
    a.CALL("render"); a.SYS(SYS_FLUSH)
    a.SYS(SYS_WAIT); a.std(K)
    a.if_(lambda: (a.ldd(K), a.push(0x41), a.SUB(), a.push(26), a.LT()),
          lambda: (a.ldd(K), a.push(0x20), a.OR(), a.std(K)))
    a.ldb(V_STATE); a.push(2); a.EQ(); a.JNZ("main")
    if not dev:
        a.if_(lambda: (a.ldd(K), a.push(ord("z")), a.EQ()),
              lambda: (a.CALL("try_chest"), a.JMP("main")))
    a.if_(lambda: (a.ldb(V_STATE), a.push(1), a.EQ()),
          lambda: (a.ldd(V_LEVEL), a.push(1), a.ADD(), a.std(V_LEVEL),
                   a.CALL("load_room"), a.JMP("main")))
    a.if_(lambda: (a.ldd(K), a.push(ord("r")), a.EQ()),
          lambda: (a.CALL("load_room"), a.JMP("main")))
    for d, ch in enumerate("wasd"):
        a.if_(lambda ch=ch: (a.ldd(K), a.push(ord(ch)), a.EQ()),
              lambda d=d: (a.push(d), a.CALL("try_move"), a.JMP("main")))
    a.ldd(K); a.ldw(V_HK); a.CALLI()
    a.JMP("main")

    # ------------------------------------------------------- clr_line(line)
    CL_L, CL_I = a.var(), a.var()
    a.label("clr_line")
    a.std(CL_L)
    a.loop(CL_I, lambda: a.push(SCOLS),
           lambda: (a.push(0), a.ldd(CL_L), a.push(SCOLS), a.MUL(), a.push(ST), a.ADD(),
                    a.ldd(CL_I), a.ADD(), a.STB()))
    a.RET()

    # ----------------------------------------------------- puts(dst, src)
    PS_D, PS_S = a.var(), a.var()
    a.label("puts")
    a.std(PS_S); a.std(PS_D)
    a.label("puts_top")
    a.ldd(PS_S); a.LDB(); a.DUP(); a.JZ("puts_end")
    a.ldd(PS_D); a.STB()
    a.ldd(PS_S); a.push(1); a.ADD(); a.std(PS_S)
    a.ldd(PS_D); a.push(1); a.ADD(); a.std(PS_D)
    a.JMP("puts_top")
    a.label("puts_end")
    a.DROP(); a.RET()

    # --------------------------------------------------- status(line, src)
    SS_L, SS_S = a.var(), a.var()
    a.label("status")
    a.std(SS_S); a.std(SS_L)
    a.ldd(SS_L); a.CALL("clr_line")
    a.ldd(SS_L); a.push(SCOLS); a.MUL(); a.push(ST); a.ADD(); a.ldd(SS_S); a.CALL("puts")
    a.RET()

    # ------------------------------------------- putnum(dst, n, width), zero-padded
    PN_D, PN_N, PN_W, PN_I = a.var(), a.var(), a.var(), a.var()
    a.label("putnum")
    a.std(PN_W); a.std(PN_N); a.std(PN_D)
    a.loop(PN_I, lambda: a.ldd(PN_W),
           lambda: (a.ldd(PN_N), a.push(10), a.MODU(), a.push(0x30), a.ADD(),
                    a.ldd(PN_D), a.ldd(PN_W), a.ADD(), a.push(1), a.SUB(), a.ldd(PN_I), a.SUB(),
                    a.STB(),
                    a.ldd(PN_N), a.push(10), a.DIVU(), a.std(PN_N)))
    a.RET()

    # ------------------------------------------------------------ load_room
    LR_G, LR_K, LR_I, LR_C = a.var(), a.var(), a.var(), a.var()

    def desc(off, wide=True):
        a.ldw(V_DESC); a.push(off); a.ADD(); a.LDW() if wide else a.LDB()

    a.label("load_room")
    a.loop(LR_I, lambda: a.push(ROWS * COLS),
           lambda: (a.push(0), a.push(FB), a.ldd(LR_I), a.ADD(), a.STB()))
    if not dev:
        a.ldd(V_LEVEL); a.push(GEN.FIRST); a.LT(); a.JZ("lr_gen")
    a.ldd(V_LEVEL); a.push(2); a.MUL(); a.push("rooms"); a.ADD(); a.LDW(); a.stw(V_DESC)
    desc(0, False); a.stb(V_W)
    desc(1, False); a.stb(V_H)
    a.ldb(V_W); a.ldb(V_H); a.MUL(); a.stw(V_N)
    desc(2); a.std(LR_G)
    desc(20, False); a.std(LR_K)
    a.loop(LR_I, lambda: a.ldw(V_N),
           lambda: (a.ldd(LR_G), a.ldd(LR_I), a.ADD(), a.LDB(),
                    a.ldd(LR_K), a.ldd(LR_I), a.push(7), a.MUL(), a.ADD(), a.push(0xFF), a.AND(),
                    a.XOR(), a.push(GRID), a.ldd(LR_I), a.ADD(), a.STB()))
    desc(4); a.stw(V_PX)
    desc(6, False); a.stb(V_NCR)
    desc(7, False); a.stb(V_NV)
    desc(8); a.std(LR_C)
    desc(10); a.stw(V_VENTS)
    desc(12); a.stw(V_PAR)
    desc(14); a.stw(V_HK)
    desc(16); a.stw(V_HW)

    def crate_init():
        a.ldd(LR_C); a.ldd(LR_I); a.push(2); a.MUL(); a.ADD(); a.LDW(); a.DUP()
        a.push(CR); a.ldd(LR_I); a.push(2); a.MUL(); a.ADD(); a.STW()
        a.push(GRID); a.ADD(); a.DUP(); a.LDB(); a.push(CRATE); a.OR(); a.SWAP(); a.STB()

    a.loop(LR_I, lambda: a.ldb(V_NCR), crate_init)
    desc(18); a.stw(V_TITLE)
    if not dev:
        a.JMP("lr_common")
        a.label("lr_gen")
        a.CALL("gen_level")
        a.label("lr_common")
    a.push(0); a.stw(V_PUSH)
    a.push(0); a.stb(V_STATE)
    a.push(0); a.stb(V_READY)
    a.push(0); a.push("s_level"); a.CALL("status")
    a.push(ST + 6); a.ldd(V_LEVEL); a.push(1); a.ADD(); a.push(6); a.CALL("putnum")
    a.push(ST + 14); a.ldw(V_TITLE); a.CALL("puts")
    a.push(2); a.push("s_help"); a.CALL("status")
    a.RET()

    # ------------------------------------------------------------- all_done
    AD_R, AD_I = a.var(), a.var()
    a.label("all_done")
    a.push(1); a.std(AD_R)

    def ad_body():
        skip = a.new("ok")
        a.push(CR); a.ldd(AD_I); a.push(2); a.MUL(); a.ADD(); a.LDW()
        a.push(GRID); a.ADD(); a.LDB(); a.push(0x0F); a.AND(); a.push(T_TARGET); a.EQ()
        a.JNZ(skip)
        a.push(0); a.std(AD_R)
        a.label(skip)

    a.loop(AD_I, lambda: a.ldb(V_NCR), ad_body)
    a.ldd(AD_R); a.RET()

    # --------------------------------------------------------------- render
    RD_I, RD_T, RD_Y, RD_C = a.var(), a.var(), a.var(), a.var()
    a.label("render")
    a.CALL("all_done"); a.stb(V_DONE)

    def rd_body():
        a.push(GRID); a.ldd(RD_I); a.ADD(); a.LDB(); a.std(RD_T)
        a.ldd(RD_T); a.push(0x0F); a.AND(); a.std(RD_Y)
        a.if_(lambda: (a.ldd(RD_T), a.push(CRATE), a.AND()),
              lambda: a.if_(lambda: (a.ldd(RD_Y), a.push(T_TARGET), a.EQ()),
                            lambda: a.push(ord("*")), lambda: a.push(ord("$"))),
              lambda: (a.ldd(RD_Y), a.push("tiles"), a.ADD(), a.LDB(),
                       a.if_(lambda: (a.ldd(RD_Y), a.push(T_EXIT), a.EQ(), a.ldb(V_DONE), a.AND()),
                             lambda: (a.DROP(), a.push(ord(">")))),
                       a.if_(lambda: (a.ldd(RD_Y), a.push(T_EXIT), a.EQ(), a.ldb(V_READY), a.AND()),
                             lambda: (a.DROP(), a.push(ord("C"))))))
        a.std(RD_C)
        a.if_(lambda: (a.ldd(RD_I), a.ldw(V_PX), a.EQ()),
              lambda: (a.if_(lambda: (a.ldd(RD_Y), a.push(T_TARGET), a.EQ()),
                             lambda: a.push(ord("+")), lambda: a.push(ord("@"))), a.std(RD_C)))
        a.ldd(RD_C); a.push(FB); a.ldd(RD_I); a.ADD(); a.STB()

    a.loop(RD_I, lambda: a.ldw(V_N), rd_body)
    a.push(1); a.push("s_push"); a.CALL("status")
    a.push(ST + SCOLS + 7); a.ldw(V_PUSH); a.push(3); a.CALL("putnum")
    a.if_(lambda: a.ldw(V_PAR),
          lambda: (a.push(ST + SCOLS + 12), a.push("s_par"), a.CALL("puts"),
                   a.push(ST + SCOLS + 16), a.ldw(V_PAR), a.push(3), a.CALL("putnum")))
    if not dev:
        a.push(ST + SCOLS + 21); a.push("s_chests"); a.CALL("puts")
        a.push(ST + SCOLS + 28); a.ldd(V_CHESTS); a.push(7); a.CALL("putnum")
    a.RET()

    # -------------------------------------------------------- try_move(dir)
    TM = {k: a.var() for k in "D O P T Y N T2 Y2 J K".split()}
    a.label("try_move")
    a.std(TM["D"])
    a.push(2); a.push("s_help"); a.CALL("status")
    a.push("dh"); a.ldd(TM["D"]); a.push(4); a.MUL(); a.ADD(); a.LDD()
    a.push("dv"); a.ldd(TM["D"]); a.push(4); a.MUL(); a.ADD(); a.LDD()
    a.ldb(V_W); a.MUL(); a.ADD(); a.std(TM["O"])
    a.ldw(V_PX); a.ldd(TM["O"]); a.ADD(); a.push(0xFFFF); a.AND(); a.std(TM["P"])
    a.push(GRID); a.ldd(TM["P"]); a.ADD(); a.LDB(); a.std(TM["T"])
    a.ldd(TM["T"]); a.push(0x0F); a.AND(); a.std(TM["Y"])
    a.ldd(TM["Y"]); a.push(T_WALL); a.EQ(); a.ldd(TM["Y"]); a.push(T_VOID); a.EQ(); a.OR()
    a.JNZ("tm_ret")
    a.if_(lambda: (a.ldd(TM["Y"]), a.push(T_EXIT), a.EQ()),
          lambda: (a.CALL("all_done"), a.JZ("tm_ret"), a.ldw(V_HW), a.CALLI(), a.RET()))

    def push_crate():
        a.ldd(TM["P"]); a.ldd(TM["O"]); a.ADD(); a.push(0xFFFF); a.AND(); a.std(TM["N"])
        a.push(GRID); a.ldd(TM["N"]); a.ADD(); a.LDB(); a.std(TM["T2"])
        a.ldd(TM["T2"]); a.push(CRATE); a.AND(); a.JNZ("tm_ret")
        a.ldd(TM["T2"]); a.push(0x0F); a.AND(); a.std(TM["Y2"])
        a.ldd(TM["Y2"]); a.push(T_WALL); a.EQ()
        a.ldd(TM["Y2"]); a.push(T_EXIT); a.EQ(); a.OR()
        a.ldd(TM["Y2"]); a.push(T_VOID); a.EQ(); a.OR()
        a.JNZ("tm_ret")
        a.loop(TM["J"], lambda: a.ldb(V_NCR),
               lambda: a.if_(lambda: (a.push(CR), a.ldd(TM["J"]), a.push(2), a.MUL(), a.ADD(),
                                      a.LDW(), a.ldd(TM["P"]), a.EQ()),
                             lambda: (a.ldd(TM["J"]), a.std(TM["K"]))))
        a.ldd(TM["N"]); a.push(CR); a.ldd(TM["K"]); a.push(2); a.MUL(); a.ADD(); a.STW()
        a.push(GRID); a.ldd(TM["P"]); a.ADD(); a.DUP(); a.LDB(); a.push(0xFF ^ CRATE); a.AND()
        a.SWAP(); a.STB()
        a.push(GRID); a.ldd(TM["N"]); a.ADD(); a.DUP(); a.LDB(); a.push(CRATE); a.OR()
        a.SWAP(); a.STB()
        a.ldw(V_PUSH); a.push(1); a.ADD(); a.stw(V_PUSH)

    a.if_(lambda: (a.ldd(TM["T"]), a.push(CRATE), a.AND()), push_crate)
    a.ldd(TM["P"]); a.stw(V_PX)
    a.label("tm_ret")
    a.RET()

    # ---------------------------------------------------------------- hooks
    a.label("hk_none")
    a.DROP(); a.RET()

    a.label("hw_clear")
    a.push(1); a.stb(V_STATE)
    if dev:
        a.push(2); a.push("s_clear"); a.CALL("status")
    else:
        a.push(1); a.stb(V_READY)
        a.push(0); a.push("s_lvlclear"); a.CALL("status")
        a.push(2); a.push("s_chestready"); a.CALL("status")
    a.RET()

    if not dev:
        # ------------------------------------- try_chest (Z): one chest per cleared level
        a.label("try_chest")
        a.ldb(V_STATE); a.push(1); a.EQ(); a.JZ("tc_locked")
        a.ldb(V_READY); a.JZ("tc_empty")
        a.push(0); a.stb(V_READY)
        a.JMP("open_chest")
        a.label("tc_locked")
        a.push(2); a.push("s_locked"); a.CALL("status"); a.RET()
        a.label("tc_empty")
        a.push(2); a.push("s_empty"); a.CALL("status"); a.RET()

        H2_C, H2_I, H2_S, H2_P = a.var(), a.var(), a.var(), a.var()
        a.label("hw_room2")
        a.push(0x01234567); a.std(H2_C)
        a.loop(H2_I, lambda: a.ldw(V_N),
               lambda: (a.ldd(H2_C), a.push(33), a.MUL(), a.push(GRID), a.ldd(H2_I), a.ADD(),
                        a.LDB(), a.ADD(), a.std(H2_C)))
        a.ldd(H2_C); a.std(H2_S)
        a.push("enc_start"); a.std(H2_P)
        a.label("h2_top")
        a.ldd(H2_P); a.push("enc_end"); a.LT(); a.JZ("hw_clear")
        a.ldd(H2_S); a.push(1103515245); a.MUL(); a.push(12345); a.ADD(); a.std(H2_S)
        a.ldd(H2_P); a.LDB(); a.ldd(H2_S); a.push(16); a.SHR(); a.push(0xFF); a.AND(); a.XOR()
        a.ldd(H2_P); a.STB()
        a.ldd(H2_P); a.push(1); a.ADD(); a.std(H2_P)
        a.JMP("h2_top")

        # ------------------------------------------------- open_chest (Z key)
        a.label("open_chest")
        a.ldd(V_CHESTS); a.push(1); a.ADD(); a.std(V_CHESTS)
        for op, sh in (("SHL", 13), ("SHR", 17), ("SHL", 5)):        # xorshift32
            a.ldd(V_RNG); a.ldd(V_RNG); a.push(sh); a.op(op); a.XOR(); a.std(V_RNG)
        a.ldd(V_CHESTS); a.push(loot.GUARD); a.GT()
        a.ldd(V_RNG); a.push(loot.THRESHOLD); a.LT(); a.AND()
        a.JNZ("token_drop")
        a.push(2); a.push("s_chest"); a.CALL("status")
        a.push(ST + 2 * SCOLS + 6); a.ldd(V_CHESTS); a.push(7); a.CALL("putnum")
        a.push(ST + 2 * SCOLS + 13); a.push("s_colon"); a.CALL("puts")
        a.push(ST + 2 * SCOLS + 15)
        a.push("loot"); a.ldd(V_RNG); a.push(24); a.SHR(); a.push(7); a.AND(); a.push(2); a.MUL()
        a.ADD(); a.LDW(); a.CALL("puts")
        a.RET()

        # ------------------------------------- token_drop: decrypt the flag
        W_K1, W_K2, W_X, W_R, W_I, W_C = (a.var() for _ in range(6))
        a.label("token_drop")
        a.push(CC.K1_INIT); a.std(W_K1); a.push(CC.K2_INIT); a.std(W_K2)
        a.ldd(W_K1); a.ldd(V_RNG); a.XOR(); a.std(W_X)
        a.ldd(W_X); a.push(5); a.SHL(); a.ldd(W_X); a.push(27); a.SHR(); a.OR()
        a.push(0x9E3779B1); a.MUL(); a.std(W_K1)
        a.ldd(W_K2); a.ldd(V_CHESTS); a.ADD(); a.push(0x85EBCA77); a.MUL()
        a.ldd(W_K1); a.push(15); a.SHR(); a.XOR(); a.std(W_K2)

        def warm():
            a.ldd(W_K1); a.ldd(W_K2); a.ADD(); a.std(W_K1)
            a.ldd(W_K2); a.push(9); a.SHL(); a.ldd(W_K2); a.push(23); a.SHR(); a.OR()
            a.ldd(W_K1); a.XOR(); a.std(W_K2)
            a.ldd(W_K1); a.push(0x2C1B3C6D); a.MUL(); a.push(0x297A2D39); a.ADD(); a.std(W_K1)

        a.loop(W_R, lambda: a.push(16), warm)
        a.push(2); a.CALL("clr_line")

        def dec():
            ok = a.new("pr")
            a.ldd(W_K1); a.push(0x6D2B79F5); a.ADD(); a.std(W_K1)
            a.ldd(W_K2); a.ldd(W_K1); a.XOR(); a.push(0x85EBCA6B); a.MUL(); a.std(W_K2)
            a.ldd(W_K2); a.ldd(W_K2); a.push(13); a.SHR(); a.XOR(); a.std(W_K2)
            a.push("flag_ct"); a.ldd(W_I); a.ADD(); a.LDB()
            a.ldd(W_K1); a.ldd(W_K2); a.XOR(); a.push(24); a.SHR(); a.XOR(); a.std(W_C)
            a.ldd(W_C); a.push(0x20); a.SUB(); a.push(0x5F); a.LT(); a.JNZ(ok)
            a.push(ord("?")); a.std(W_C)
            a.label(ok)
            a.ldd(W_C); a.push(ST + 2 * SCOLS); a.ldd(W_I); a.ADD(); a.STB()

        a.loop(W_I, lambda: a.push(len(flag)), dec)
        a.push(0); a.push("s_token"); a.CALL("status")
        a.push(2); a.stb(V_STATE)
        a.RET()

    # ----------------------------------------------------------------- data
    a.label("tiles"); a.raw(b"_#.=_ ")       # floor wall target exit vent(=floor!) void
    a.label("dh"); a.dd(0, -1, 0, 1)
    a.label("dv"); a.dd(-1, 0, 1, 0)
    a.label("rooms"); a.dw("room1", "room2", "room3")
    a.label("s_level"); a.asciz("LEVEL ")
    a.label("s_help")
    a.asciz("WASD: move    R: restart room" if dev else "WASD: move   R: restart level")
    a.label("s_clear"); a.asciz("TASK COMPLETE!  press any key")
    a.label("s_push"); a.asciz("PUSHES ")
    a.label("s_par"); a.asciz("PAR ")
    if not dev:
        a.label("s_chests"); a.asciz("CHESTS ")
        a.label("s_lvlclear"); a.asciz("LEVEL CLEAR!   any key: next level")
        a.label("s_chestready"); a.asciz("reward chest unlocked: press Z")
        a.label("s_locked"); a.asciz("chest locked: clear the level first")
        a.label("s_empty"); a.asciz("you already looted this chest")
    emit_room(a, "room1", LV.ROOM1, TITLES[0], GRID_KEYS[0], 0, "hk_none", "hw_clear")
    emit_room(a, "room2", LV.ROOM2, TITLES[1], GRID_KEYS[1], 0, "hk_none",
              "hw_clear" if dev else "hw_room2")

    if dev:
        a.label("s_todo"); a.asciz("TODO: ship room 3 encrypted, crewmates must not peek")
        emit_room(a, "room3", DEV_ROOM3, "UNDER CONSTRUCTION", GRID_KEYS[2], 0, "hk_none",
                  "hw_clear")
        return a.assemble(opmap), dict(a.labels)

    # ---------------------------------------------------------- loot data
    a.label("s_chest"); a.asciz("CHEST ")
    a.label("s_colon"); a.asciz(": ")
    a.label("s_token"); a.asciz("*** FLAGTOKEN DROPPED! GG ***")
    for i, item in enumerate(loot.LOOT):
        a.label(f"loot_{i}"); a.asciz(item)
    a.label("loot"); a.dw(*(f"loot_{i}" for i in range(len(loot.LOOT))))
    a.label("flag_ct"); a.raw(b"\0" * len(flag))  # patched by build.py

    # --------------------------------------------- encrypted region: room 3
    a.label("enc_start")
    emit_room(a, "room3", LV.ROOM3, TITLES[2], GRID_KEYS[2], par3, "hk_room3", "hw_clear")

    VK_Q, VK_J, VK_E = a.var(), a.var(), a.var()
    a.label("hk_room3")
    a.push(ord("v")); a.EQ(); a.JZ("vk_ret")
    a.push(GRID); a.ldw(V_PX); a.ADD(); a.LDB(); a.push(0x0F); a.AND(); a.push(T_VENT); a.EQ()
    a.JZ("vk_ret")
    a.push(0xFFFF); a.std(VK_Q)

    def vk_body():
        a.ldw(V_VENTS); a.ldd(VK_J); a.push(4); a.MUL(); a.ADD(); a.std(VK_E)
        a.if_(lambda: (a.ldd(VK_E), a.LDW(), a.ldw(V_PX), a.EQ()),
              lambda: (a.ldd(VK_E), a.push(2), a.ADD(), a.LDW(), a.std(VK_Q)))
        a.if_(lambda: (a.ldd(VK_E), a.push(2), a.ADD(), a.LDW(), a.ldw(V_PX), a.EQ()),
              lambda: (a.ldd(VK_E), a.LDW(), a.std(VK_Q)))

    a.loop(VK_J, lambda: a.ldb(V_NV), vk_body)
    a.ldd(VK_Q); a.push(0xFFFF); a.EQ(); a.JNZ("vk_ret")
    a.push(GRID); a.ldd(VK_Q); a.ADD(); a.LDB(); a.push(CRATE); a.AND(); a.JNZ("vk_ret")
    a.ldd(VK_Q); a.stw(V_PX)
    a.push(2); a.push("s_vent"); a.CALL("status")
    a.label("vk_ret")
    a.RET()

    a.label("s_vent"); a.asciz("* you vented. kinda sus. *")

    emit_generator(a)
    a.label("enc_end")
    return a.assemble(opmap), dict(a.labels)


def offset_of(a, dvar, dst):
    """dst = dh[d] + W * dv[d]   (d in the 32-bit RAM cell dvar)"""
    a.push("dh"); a.ldd(dvar); a.push(4); a.MUL(); a.ADD(); a.LDD()
    a.push("dv"); a.ldd(dvar); a.push(4); a.MUL(); a.ADD(); a.LDD()
    a.ldb(V_W); a.MUL(); a.ADD(); a.std(dst)


def emit_generator(a):
    """gen_level / flood / exit_ok / rnd + packed templates. Mirror: gen.py"""
    T = GEN.TEMPLATES

    # rnd() -> u16      LCG over V_G
    a.label("rnd")
    a.ldd(V_G); a.push(1664525); a.MUL(); a.push(1013904223); a.ADD(); a.DUP(); a.std(V_G)
    a.push(16); a.SHR(); a.RET()

    # flood(p): VIS[c] = 1 for every cell reachable from p over empty floor/targets
    FL_P, FL_I, FL_T, FL_C, FL_D, FL_O, FL_N = (a.var() for _ in range(7))
    a.label("flood")
    a.std(FL_P)
    a.loop(FL_I, lambda: a.ldw(V_N), lambda: (a.push(0), a.push(VIS), a.ldd(FL_I), a.ADD(), a.STB()))
    a.push(0); a.std(FL_T)

    def fl_push(src):
        src()
        a.push(STK); a.ldd(FL_T); a.push(2); a.MUL(); a.ADD(); a.STW()
        a.ldd(FL_T); a.push(1); a.ADD(); a.std(FL_T)

    fl_push(lambda: a.ldd(FL_P))
    a.push(1); a.push(VIS); a.ldd(FL_P); a.ADD(); a.STB()
    a.label("fl_top")
    a.ldd(FL_T); a.JZ("fl_end")
    a.ldd(FL_T); a.push(1); a.SUB(); a.std(FL_T)
    a.push(STK); a.ldd(FL_T); a.push(2); a.MUL(); a.ADD(); a.LDW(); a.std(FL_C)

    def fl_dir():
        offset_of(a, FL_D, FL_O)
        a.ldd(FL_C); a.ldd(FL_O); a.ADD(); a.push(0xFFFF); a.AND(); a.std(FL_N)
        a.if_(lambda: (a.push(VIS), a.ldd(FL_N), a.ADD(), a.LDB(), a.push(0), a.EQ(),
                       a.push(GRID), a.ldd(FL_N), a.ADD(), a.LDB(), a.DUP(), a.push(0), a.EQ(),
                       a.SWAP(), a.push(T_TARGET), a.EQ(), a.OR(), a.AND()),
              lambda: (a.push(1), a.push(VIS), a.ldd(FL_N), a.ADD(), a.STB(),
                       fl_push(lambda: a.ldd(FL_N))))

    a.loop(FL_D, lambda: a.push(4), fl_dir)
    a.JMP("fl_top")
    a.label("fl_end")
    a.RET()

    # exit_ok() -> 1 if a visited cell touches the exit
    EX_R, EX_I = a.var(), a.var()
    a.label("exit_ok")
    a.push(0); a.std(EX_R)

    def ex_body():
        def vis_at(sign, w):
            a.push(VIS); a.ldd(EX_I); a.ADD()
            a.ldb(V_W) if w else a.push(1)
            a.op("ADD" if sign > 0 else "SUB"); a.LDB()

        def acc():
            vis_at(-1, False); vis_at(1, False); a.OR()
            vis_at(-1, True); a.OR(); vis_at(1, True); a.OR()
            a.ldd(EX_R); a.OR(); a.std(EX_R)

        a.if_(lambda: (a.push(GRID), a.ldd(EX_I), a.ADD(), a.LDB(), a.push(T_EXIT), a.EQ()), acc)

    a.loop(EX_I, lambda: a.ldw(V_N), ex_body)
    a.ldd(EX_R); a.RET()

    # gen_level(): build level V_LEVEL into GRID / CR / PX / ...
    G = {k: a.var() for k in "N P K Q I C J S STEPS M D OFF NP BACK".split()}
    a.label("gen_level")
    a.ldd(V_LEVEL); a.push(GEN.FIRST); a.SUB(); a.std(G["N"])
    a.ldd(G["N"]); a.push(0x9E3779B1); a.MUL(); a.push(0x5EEDC0DE); a.XOR(); a.std(V_G)
    a.CALL("rnd"); a.push(len(T)); a.MODU(); a.push(2); a.MUL(); a.push("tpl"); a.ADD(); a.LDW()
    a.std(G["P"])
    a.push(COLS); a.stb(V_W)
    a.ldd(G["P"]); a.LDB(); a.stb(V_H)
    a.ldb(V_W); a.ldb(V_H); a.MUL(); a.stw(V_N)
    a.ldd(G["P"]); a.push(4); a.ADD(); a.LDW(); a.stw(V_TITLE)
    a.push(0); a.stw(V_PAR); a.push(0); a.stb(V_NV)
    a.push("hk_none"); a.stw(V_HK); a.push("hw_clear"); a.stw(V_HW)
    a.ldd(G["N"]); a.push(6); a.DIVU(); a.std(G["K"])
    a.if_(lambda: (a.ldd(G["K"]), a.push(2), a.GT()), lambda: (a.push(2), a.std(G["K"])))
    a.ldd(G["K"]); a.push(2); a.ADD(); a.std(G["K"])
    a.ldd(G["K"]); a.stb(V_NCR)

    a.label("g_retry")
    a.ldd(G["P"]); a.push(2); a.ADD(); a.LDW(); a.std(G["Q"])
    a.loop(G["I"], lambda: a.ldw(V_N),
           lambda: (a.ldd(G["Q"]), a.ldd(G["I"]), a.push(2), a.SHR(), a.ADD(), a.LDB(),
                    a.ldd(G["I"]), a.push(3), a.AND(), a.push(2), a.MUL(), a.SHR(),
                    a.push(3), a.AND(), a.push("tmap"), a.ADD(), a.LDB(),
                    a.push(GRID), a.ldd(G["I"]), a.ADD(), a.STB()))

    def pick_floor(dst):
        top = a.new("pick")
        a.label(top)
        a.CALL("rnd"); a.ldw(V_N); a.MODU(); a.std(dst)
        a.push(GRID); a.ldd(dst); a.ADD(); a.LDB(); a.JNZ(top)

    def place_crate():
        pick_floor(G["C"])
        a.push(T_TARGET | CRATE); a.push(GRID); a.ldd(G["C"]); a.ADD(); a.STB()
        a.ldd(G["C"]); a.push(CR); a.ldd(G["J"]); a.push(2); a.MUL(); a.ADD(); a.STW()

    a.loop(G["J"], lambda: a.ldd(G["K"]), place_crate)
    pick_floor(G["C"])
    a.ldd(G["C"]); a.stw(V_PX)
    a.ldw(V_PX); a.CALL("flood")
    a.CALL("exit_ok"); a.JZ("g_retry")

    # random walk with pulls; keep walking while the crates all still sit on targets
    a.ldd(G["N"]); a.std(G["M"])
    a.if_(lambda: (a.ldd(G["M"]), a.push(32), a.GT()), lambda: (a.push(32), a.std(G["M"])))
    a.ldd(G["K"]); a.push(8); a.MUL(); a.push(24); a.ADD(); a.ldd(G["M"]); a.ADD()
    a.std(G["STEPS"])
    a.push(0); a.std(G["S"])
    a.label("g_loop")
    a.ldd(G["S"]); a.ldd(G["STEPS"]); a.LT(); a.JNZ("g_step")
    a.CALL("all_done"); a.JZ("g_end")
    a.ldd(G["S"]); a.ldd(G["STEPS"]); a.push(400); a.ADD(); a.LT(); a.JZ("g_retry")   # still solved
    a.label("g_step")
    a.ldd(G["S"]); a.push(1); a.ADD(); a.std(G["S"])
    a.CALL("rnd"); a.push(3); a.AND(); a.std(G["D"])
    offset_of(a, G["D"], G["OFF"])
    a.ldw(V_PX); a.ldd(G["OFF"]); a.ADD(); a.push(0xFFFF); a.AND(); a.std(G["NP"])
    a.push(GRID); a.ldd(G["NP"]); a.ADD(); a.LDB(); a.std(G["C"])
    a.ldd(G["C"]); a.push(0); a.EQ(); a.ldd(G["C"]); a.push(T_TARGET); a.EQ(); a.OR()
    a.JZ("g_loop")
    a.ldw(V_PX); a.ldd(G["OFF"]); a.SUB(); a.push(0xFFFF); a.AND(); a.std(G["BACK"])
    a.push(GRID); a.ldd(G["BACK"]); a.ADD(); a.LDB(); a.push(CRATE); a.AND(); a.JZ("g_move")
    a.CALL("rnd"); a.push(1); a.AND(); a.JZ("g_move")
    a.loop(G["J"], lambda: a.ldd(G["K"]),
           lambda: a.if_(lambda: (a.push(CR), a.ldd(G["J"]), a.push(2), a.MUL(), a.ADD(), a.LDW(),
                                  a.ldd(G["BACK"]), a.EQ()),
                         lambda: (a.ldw(V_PX), a.push(CR), a.ldd(G["J"]), a.push(2), a.MUL(),
                                  a.ADD(), a.STW())))
    a.push(GRID); a.ldd(G["BACK"]); a.ADD(); a.DUP(); a.LDB(); a.push(0xFF ^ CRATE); a.AND()
    a.SWAP(); a.STB()
    a.push(GRID); a.ldw(V_PX); a.ADD(); a.DUP(); a.LDB(); a.push(CRATE); a.OR(); a.SWAP(); a.STB()
    a.label("g_move")
    a.ldd(G["NP"]); a.stw(V_PX)
    a.JMP("g_loop")
    a.label("g_end")
    a.RET()

    # templates: H, 0, packed 2-bit cells (w), title (w)
    a.label("tmap"); a.raw(bytes(GEN.TMAP))
    a.label("tpl"); a.dw(*(f"tpl_{i}" for i in range(len(T))))
    for i, (title, rows) in enumerate(T):
        a.label(f"tpl_{i}")
        a.raw([len(rows), 0]); a.dw(f"tpl_{i}_p"); a.dw(f"tpl_{i}_t")
        a.label(f"tpl_{i}_p"); a.raw(GEN.pack(rows))
        a.label(f"tpl_{i}_t"); a.asciz(title)
