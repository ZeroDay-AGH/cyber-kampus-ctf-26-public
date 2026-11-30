"""Reference CART-8 emulator (same semantics as engine.js)."""
from vmspec import ARGLEN, COLS, FB, MASK, MEM_SIZE, ROWS, SCOLS, SROWS, ST

M32 = 0xFFFFFFFF


class VM:
    def __init__(self, rom, opmap):
        self.M = bytearray(MEM_SIZE)
        self.M[: len(rom)] = rom
        self.dec = {v: k for k, v in opmap.items()}
        self.S, self.R = [], []
        self.P = 0
        self.halted = False
        self.keys = []
        self.frames = 0

    def rd(self, n):
        v = 0
        for i in range(n):
            v |= self.M[(self.P + i) & MASK] << (8 * i)
        self.P = (self.P + n) & MASK
        return v

    def pop(self):
        return self.S.pop() if self.S else 0

    def push(self, v):
        self.S.append(v & M32)

    def ld(self, a, n):
        return sum(self.M[(a + i) & MASK] << (8 * i) for i in range(n))

    def st(self, a, v, n):
        for i in range(n):
            self.M[(a + i) & MASK] = (v >> (8 * i)) & 0xFF

    def run(self, max_steps=20_000_000):
        steps = 0
        while not self.halted and steps < max_steps:
            steps += 1
            at = self.P
            name = self.dec.get(self.rd(1), "HALT")
            n = ARGLEN[name]
            imm = self.rd(n) if n else 0
            if name == "HALT":
                self.halted = True
            elif name == "NOP":
                pass
            elif name.startswith("PUSH"):
                self.push(imm)
            elif name == "DUP":
                v = self.pop(); self.push(v); self.push(v)
            elif name == "DROP":
                self.pop()
            elif name == "SWAP":
                b = self.pop(); a = self.pop(); self.push(b); self.push(a)
            elif name == "OVER":
                b = self.pop(); a = self.pop(); self.push(a); self.push(b); self.push(a)
            elif name in BIN:
                b = self.pop(); a = self.pop(); self.push(BIN[name](a, b))
            elif name == "NOT":
                self.push(~self.pop())
            elif name == "JMP":
                self.P = imm
            elif name == "JZ":
                if self.pop() == 0:
                    self.P = imm
            elif name == "JNZ":
                if self.pop() != 0:
                    self.P = imm
            elif name == "CALL":
                self.R.append(self.P); self.P = imm
            elif name == "CALLI":
                t = self.pop(); self.R.append(self.P); self.P = t & MASK
            elif name == "RET":
                if not self.R:
                    self.halted = True
                else:
                    self.P = self.R.pop()
            elif name in ("LDB", "LDW", "LDD"):
                self.push(self.ld(self.pop(), {"LDB": 1, "LDW": 2, "LDD": 4}[name]))
            elif name in ("STB", "STW", "STD"):
                a = self.pop(); v = self.pop()
                self.st(a, v, {"STB": 1, "STW": 2, "STD": 4}[name])
            elif name == "SYS":
                if imm == 0:
                    if not self.keys:
                        self.P = at
                        return "wait"
                    self.push(self.keys.pop(0))
                elif imm == 1:
                    self.frames += 1
            if len(self.S) > 256 or len(self.R) > 64:
                raise RuntimeError(f"stack overflow at {at:#x}")
        return "halt" if self.halted else "steps"

    def press(self, keys):
        for k in keys:
            self.keys.append(ord(k))
            self.run()

    def screen(self):
        rows = []
        for r in range(ROWS):
            rows.append("".join(chr(self.M[FB + r * COLS + c] or 32) for c in range(COLS)))
        st = []
        for r in range(SROWS):
            st.append("".join(chr(self.M[ST + r * SCOLS + c] or 32) for c in range(SCOLS)))
        return rows, st


BIN = {
    "ADD": lambda a, b: a + b,
    "SUB": lambda a, b: a - b,
    "MUL": lambda a, b: a * b,
    "DIVU": lambda a, b: a // b if b else 0,
    "MODU": lambda a, b: a % b if b else 0,
    "AND": lambda a, b: a & b,
    "OR": lambda a, b: a | b,
    "XOR": lambda a, b: a ^ b,
    "SHL": lambda a, b: a << (b & 31),
    "SHR": lambda a, b: a >> (b & 31),
    "EQ": lambda a, b: int(a == b),
    "LT": lambda a, b: int(a < b),
    "GT": lambda a, b: int(a > b),
}
