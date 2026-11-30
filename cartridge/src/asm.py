"""Two-pass assembler for CART-8, driven from Python (see game.py)."""
import struct

from vmspec import ARGLEN


class Asm:
    def __init__(self):
        self.items = []
        self.labels = {}
        self.pc = 0
        self._n = 0
        self._ram = 0x2400

    # ---- labels / ram ----------------------------------------------------
    def label(self, name):
        assert name not in self.labels, name
        self.labels[name] = self.pc

    def new(self, hint="L"):
        self._n += 1
        return f".{hint}{self._n}"

    def var(self, size=4):
        a = self._ram
        self._ram += size
        assert self._ram <= 0x2800, "temp RAM exhausted"
        return a

    def resolve(self, v):
        if isinstance(v, int):
            return v
        off = 0
        if "+" in v:
            v, o = v.split("+")
            off = int(o, 0)
        return self.labels[v] + off

    # ---- emission --------------------------------------------------------
    def op(self, name, arg=None):
        self.items.append(("op", name, arg))
        self.pc += 1 + ARGLEN[name]

    def raw(self, data):
        self.items.append(("raw", bytes(data)))
        self.pc += len(data)

    def dw(self, *vals):
        for v in vals:
            self.items.append(("dw", v))
            self.pc += 2

    def dd(self, *vals):
        for v in vals:
            self.raw(struct.pack("<I", v & 0xFFFFFFFF))

    def asciz(self, s):
        self.raw(s.encode() + b"\0")

    # ---- helpers ---------------------------------------------------------
    def push(self, v):
        if isinstance(v, str):
            self.op("PUSH16", v)
        else:
            v &= 0xFFFFFFFF
            if v < 0x100:
                self.op("PUSH8", v)
            elif v < 0x10000:
                self.op("PUSH16", v)
            else:
                self.op("PUSH32", v)

    def __getattr__(self, name):
        # a.ADD() etc. for zero-arg ops, a.JZ(lbl) for one-arg ops
        up = name.upper()
        if up in ARGLEN and name == up:
            return lambda arg=None: self.op(up, arg)
        raise AttributeError(name)

    def ldb(self, addr):
        self.push(addr); self.op("LDB")

    def stb(self, addr):
        self.push(addr); self.op("STB")

    def ldw(self, addr):
        self.push(addr); self.op("LDW")

    def stw(self, addr):
        self.push(addr); self.op("STW")

    def ldd(self, addr):
        self.push(addr); self.op("LDD")

    def std(self, addr):
        self.push(addr); self.op("STD")

    def loop(self, var, count_fn, body_fn):
        """for (var = 0; var < count; var++) body   (var is a 32-bit RAM cell)"""
        top, end = self.new("for"), self.new("end")
        self.push(0); self.std(var)
        self.label(top)
        self.ldd(var); count_fn(); self.LT(); self.JZ(end)
        body_fn()
        self.ldd(var); self.push(1); self.ADD(); self.std(var)
        self.JMP(top)
        self.label(end)

    def if_(self, cond_fn, then_fn, else_fn=None):
        els, end = self.new("else"), self.new("fi")
        cond_fn()
        self.JZ(els if else_fn else end)
        then_fn()
        if else_fn:
            self.JMP(end)
            self.label(els)
            else_fn()
        self.label(end)

    # ---- output ----------------------------------------------------------
    def assemble(self, opmap):
        out = bytearray()
        for it in self.items:
            if it[0] == "op":
                _, name, arg = it
                out.append(opmap[name])
                n = ARGLEN[name]
                if n:
                    v = self.resolve(arg) & ((1 << (8 * n)) - 1)
                    out += v.to_bytes(n, "little")
            elif it[0] == "raw":
                out += it[1]
            elif it[0] == "dw":
                out += struct.pack("<H", self.resolve(it[1]) & 0xFFFF)
        assert len(out) == self.pc
        assert len(out) <= 0x2000, f"ROM too large: {len(out)}"
        return bytes(out)
