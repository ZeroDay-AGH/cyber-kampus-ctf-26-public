#!/usr/bin/env python3
"""Reference solve for "Cartridge". Standard library only.

  python3 solve.py cartridge.pdf

1. Parse every object in the file, both revisions included (later definitions win, but
   objects that only exist in revision 0 survive).
2. Revision 0 holds the commented devkit engine: map each opcode handler's code to its
   mnemonic, then apply that map to the stripped release engine (same handlers, shuffled
   opcode numbers).
3. Load the release ROM from the hidden "rom" form field and emulate CART-8.
4. The flag is loot: each cleared level unlocks one chest (Z). Reverse the xorshift32 PRNG and its
   0.001 % drop check, find the first chest after #100 that drops the FlagToken (an early
   roll at #64 is blocked by the guard), set the RAM counters to just before it, mark the
   level as cleared and open its chest. Rooms, vents and generated levels don't matter.
"""
import re
import sys
import zlib


# ----------------------------------------------------------------------------- PDF
def parse_pdf(data):
    objs = {}
    for m in re.finditer(rb"(\d+) 0 obj\s*(.*?)endobj", data, re.S):
        num, body = int(m.group(1)), m.group(2)
        sm = re.search(rb"stream\r?\n(.*)\r?\nendstream", body, re.S)
        if sm:
            raw = sm.group(1)
            if b"/FlateDecode" in body:
                raw = zlib.decompress(raw)
            if b"/ObjStm" in body:
                first = int(re.search(rb"/First (\d+)", body).group(1))
                n = int(re.search(rb"/N (\d+)", body).group(1))
                hdr = list(map(int, raw[:first].split()))
                for i in range(n):
                    onum, off = hdr[2 * i], hdr[2 * i + 1]
                    end = hdr[2 * i + 3] if i + 1 < n else len(raw) - first
                    objs[onum] = raw[first + off:first + end]
                continue
            objs[num] = (body, raw)
        else:
            objs[num] = body
    return objs


def text_of(o):
    return o[1] if isinstance(o, tuple) else o


def find_js(objs):
    dev, rel = None, None
    for num, o in objs.items():
        t = text_of(o)
        if b"cart_run" in t and b"case" in t and isinstance(o, tuple):
            dev = t.decode()
        m = re.search(rb"/JS <([0-9a-fA-F]+)>", t if not isinstance(o, tuple) else b"")
        if m:
            rel = bytes.fromhex(m.group(1).decode()).decode()
    return dev, rel


def find_rom(objs):
    for o in objs.values():
        t = text_of(o)
        if b"/T (rom)" in t:
            return bytes.fromhex(re.search(rb"/V \(([0-9a-f]+)\)", t).group(1).decode())
    raise SystemExit("rom field not found")


def opcode_map(dev_js, rel_js):
    code2name = {}
    for m in re.finditer(r"case (\d+):\s*// (\w+)[^\n]*\n\s*(.*?) break;", dev_js):
        code2name[m.group(3).strip()] = m.group(2)
    # the release engine is whitespace-stripped; normalise both sides the same way
    # (and undo the renaming: CART -> _$, cart_flush -> _$f, cart_run -> _$r)
    rel_js = rel_js.replace("_$f", "cart_flush").replace("_$r", "cart_run").replace("_$", "CART")
    norm = lambda s: re.sub(r"\s+", "", s)
    code2name = {norm(k): v for k, v in code2name.items()}
    ops = {}
    for m in re.finditer(r"case (\d+):(.*?)break;", rel_js):
        ops[int(m.group(1))] = code2name[norm(m.group(2))]
    assert len(ops) == 36, len(ops)
    return ops


# -------------------------------------------------------------------------- CART-8
ARGS = {"PUSH8": 1, "PUSH16": 2, "PUSH32": 4, "JMP": 2, "JZ": 2, "JNZ": 2, "CALL": 2, "SYS": 1}
BIN = {"ADD": lambda a, b: a + b, "SUB": lambda a, b: a - b, "MUL": lambda a, b: a * b,
       "DIVU": lambda a, b: a // b if b else 0, "MODU": lambda a, b: a % b if b else 0,
       "AND": lambda a, b: a & b, "OR": lambda a, b: a | b, "XOR": lambda a, b: a ^ b,
       "SHL": lambda a, b: a << (b & 31), "SHR": lambda a, b: a >> (b & 31),
       "EQ": lambda a, b: int(a == b), "LT": lambda a, b: int(a < b), "GT": lambda a, b: int(a > b)}


class Cart:
    def __init__(self, rom, ops):
        self.M = bytearray(0x4000)
        self.M[:len(rom)] = rom
        self.ops, self.S, self.R, self.P, self.keys = ops, [], [], 0, []
        self.run()

    def ld(self, a, n):
        return sum(self.M[(a + i) & 0x3FFF] << (8 * i) for i in range(n))

    def run(self):
        S, R, M = self.S, self.R, self.M
        pop = lambda: S.pop() if S else 0
        while True:
            at = self.P
            name = self.ops.get(M[self.P], "HALT")
            n = ARGS.get(name, 0)
            imm = self.ld(self.P + 1, n)
            self.P = (self.P + 1 + n) & 0x3FFF
            if name == "HALT":
                return
            if name.startswith("PUSH"):
                S.append(imm)
            elif name == "DUP":
                S.append(S[-1] if S else 0)
            elif name == "DROP":
                pop()
            elif name == "SWAP":
                b, a = pop(), pop(); S += [b, a]
            elif name == "OVER":
                b, a = pop(), pop(); S += [a, b, a]
            elif name in BIN:
                b, a = pop(), pop(); S.append(BIN[name](a, b) & 0xFFFFFFFF)
            elif name == "NOT":
                S.append(~pop() & 0xFFFFFFFF)
            elif name == "JMP":
                self.P = imm
            elif name in ("JZ", "JNZ"):
                if (pop() == 0) == (name == "JZ"):
                    self.P = imm
            elif name == "CALL":
                R.append(self.P); self.P = imm
            elif name == "CALLI":
                t = pop(); R.append(self.P); self.P = t & 0x3FFF
            elif name == "RET":
                if not R:
                    return
                self.P = R.pop()
            elif name in ("LDB", "LDW", "LDD"):
                S.append(self.ld(pop(), {"LDB": 1, "LDW": 2, "LDD": 4}[name]))
            elif name in ("STB", "STW", "STD"):
                a, v = pop(), pop()
                for i in range({"STB": 1, "STW": 2, "STD": 4}[name]):
                    M[(a + i) & 0x3FFF] = (v >> (8 * i)) & 0xFF
            elif name == "SYS" and imm == 0:
                if not self.keys:
                    self.P = at
                    return
                S.append(self.keys.pop(0))

    def press(self, s):
        for ch in s:
            self.keys.append(ord(ch))
            self.run()

    def status(self, line):
        return bytes(self.M[0x3D80 + 40 * line:0x3D80 + 40 * line + 40]).replace(b"\0", b" ").decode()


# --------------------------------------------------------------------------- loot
# Reversed from the ROM:
#   entry:       PUSH32 seed ; PUSH16 0x201c ; STD        (xorshift32 state)
#                PUSH8 0 ; PUSH16 0x2018 ; STD            (chests opened)
#   main loop:   key 'z' -> try_chest: only if STATE (0x2000) == 1 (level clear) and the
#                level's chest flag (0x2024) is still set; it clears the flag, then
#   open_chest:  chests += 1
#                s ^= s << 13 ; s ^= s >> 17 ; s ^= s << 5
#                if chests > 100 and s < 42950: token_drop    (42950 / 2^32 = 0.001 %)
#   token_drop:  key = KDF(s, chests) -> decrypts the 40-byte flag into status line 2
# One chest per cleared level means the drop at chest #211302 needs ~211k cleared levels.
STATE, CHESTS, RNG, READY = 0x2000, 0x2018, 0x201C, 0x2024
THRESHOLD, GUARD = 42950, 100


def xorshift(s):
    s ^= (s << 13) & 0xFFFFFFFF
    s ^= s >> 17
    s ^= (s << 5) & 0xFFFFFFFF
    return s


def main():
    data = open(sys.argv[1] if len(sys.argv) > 1 else "cartridge.pdf", "rb").read()
    print(f"[*] {data.count(b'%%EOF')} revisions in the file")
    objs = parse_pdf(data)
    dev_js, rel_js = find_js(objs)
    ops = opcode_map(dev_js, rel_js)
    rom = find_rom(objs)
    print(f"[*] release ROM {len(rom)} bytes, opcode table recovered from the devkit revision")
    assert ops[rom[0]] == "PUSH32"
    seed = int.from_bytes(rom[1:5], "little")
    print(f"[*] chest PRNG seed {seed:#010x}")

    s, n = seed, 0
    while True:
        prev, s, n = s, xorshift(s), n + 1
        if s < THRESHOLD:
            if n <= GUARD:
                print(f"    chest #{n} rolls a drop but is inside the first {GUARD}: ignored")
                continue
            break
    print(f"[*] first FlagToken drop: chest #{n} (state {s:#010x})")

    # don't clear 211k levels: set the counters to just before the drop, pretend the
    # current level is cleared with its chest unopened, and open it
    c = Cart(rom, ops)
    c.M[STATE] = 1
    c.M[READY] = 1
    c.M[CHESTS:CHESTS + 4] = (n - 1).to_bytes(4, "little")
    c.M[RNG:RNG + 4] = prev.to_bytes(4, "little")
    c.press("z")
    print("[+]", c.status(0).strip())
    print("[+] flag:", c.status(2).strip())


if __name__ == "__main__":
    main()
