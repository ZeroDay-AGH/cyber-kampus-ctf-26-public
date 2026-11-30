"""CART-8 virtual machine: instruction set and memory map, shared by every build tool.

Stack machine, 32-bit unsigned values, 16 KiB byte-addressed memory (addresses wrap at
0x4000), separate data stack and return stack. Binary ops pop b then a and push a OP b.
"""

# (mnemonic, immediate bytes). The list order is the opcode numbering of the dev build.
OPS = [
    ("HALT", 0), ("NOP", 0),
    ("PUSH8", 1), ("PUSH16", 2), ("PUSH32", 4),
    ("DUP", 0), ("DROP", 0), ("SWAP", 0), ("OVER", 0),
    ("ADD", 0), ("SUB", 0), ("MUL", 0), ("DIVU", 0), ("MODU", 0),
    ("AND", 0), ("OR", 0), ("XOR", 0), ("NOT", 0), ("SHL", 0), ("SHR", 0),
    ("EQ", 0), ("LT", 0), ("GT", 0),
    ("JMP", 2), ("JZ", 2), ("JNZ", 2), ("CALL", 2), ("CALLI", 0), ("RET", 0),
    ("LDB", 0), ("STB", 0), ("LDW", 0), ("STW", 0), ("LDD", 0), ("STD", 0),
    ("SYS", 1),
]
ARGLEN = dict(OPS)
NAMES = [n for n, _ in OPS]

MEM_SIZE = 0x4000
MASK = MEM_SIZE - 1

# SYS numbers
SYS_WAIT = 0   # suspend until a key arrives, then push its code
SYS_FLUSH = 1  # copy framebuffer + status lines to the screen

# screen
COLS, ROWS = 24, 13
FB = 0x3C00
ST = 0x3D80
SCOLS, SROWS = 40, 3

# tiles (low nibble of a GRID cell); bit 0x40 = crate present
T_FLOOR, T_WALL, T_TARGET, T_EXIT, T_VENT, T_VOID = range(6)
CRATE = 0x40


def opmap_dev():
    return {n: i for i, n in enumerate(NAMES)}


def opmap_release(seed):
    import random

    rnd = random.Random(seed)
    vals = rnd.sample(range(256), len(NAMES))
    return dict(zip(NAMES, vals))
