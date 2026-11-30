#!/usr/bin/env python3
"""Step 3: invert the checker and decrypt the flag from panel.com.

    python3 decrypt.py panel.com

Layout found in step 2 (offsets from the BP set by the first instruction,
`mov bp, imm16`; all values little-endian 16-bit words):

    round r (r = 0, 1) at 50*r:
      +0   8 x output slot * 2     ^ 0xa7a7
      +16  8 x mask                ^ 0x6d6d
      +32  8 x addend              - 0x3737
      +48  chaining seed           ^ 0xd3d3
    +100   8 x target words        ^ 0x5151
    +116   flag length, +118 cipher word count, +120 cipher seed, +122 ciphertext

Round r of the checker, x = eight input words:
    prev = seed; out[slot[j]] = prev = rol16(x[j] ^ prev ^ mask[j], 3) + addend[j]
Flag decryption with key = the original eight input words:
    plain[j] = (c[j] ^ prev ^ rol16(key[j % 8], 3)) - 0x126b - 0x27*j; prev = c[j]
"""
import sys
from pathlib import Path


def rol16(value, count):
    return ((value << count) | (value >> (16 - count))) & 0xffff


def ror16(value, count):
    return rol16(value, 16 - count)


def main():
    rom = Path(sys.argv[1] if len(sys.argv) > 1 else "panel.com").read_bytes()
    assert rom[0] == 0xbd, "expected mov bp, imm16 at the entry point"
    data = rom[int.from_bytes(rom[1:3], 'little') - 0x100:]   # BP is an address; the ROM loads at 0x100
    word = lambda offset: int.from_bytes(data[offset:offset + 2], 'little')
    words = lambda offset, n, fix: [fix(word(offset + 2*j)) for j in range(n)]

    # Undo round 1, then round 0, starting from the comparison target.
    state = words(100, 8, lambda w: w ^ 0x5151)
    for base in (50, 0):
        slot = words(base, 8, lambda w: (w ^ 0xa7a7) // 2)
        mask = words(base + 16, 8, lambda w: w ^ 0x6d6d)
        addend = words(base + 32, 8, lambda w: (w - 0x3737) & 0xffff)
        prev = word(base + 48) ^ 0xd3d3
        assert sorted(slot) == list(range(8)), "bad permutation: wrong ROM?"
        x = []
        for j in range(8):
            y = state[slot[j]]
            x.append(ror16((y - addend[j]) & 0xffff, 3) ^ prev ^ mask[j])
            prev = y
        state = x
    code = b''.join(w.to_bytes(2, 'little') for w in state).decode('ascii')
    print(f"[+] maintenance code: {code}")

    # The original input words are the decryption key.
    length, count, prev = word(116), word(118), word(120)
    plain = bytearray()
    for j, cipher in enumerate(words(122, count, lambda w: w)):
        plain += ((cipher ^ prev ^ rol16(state[j % 8], 3)) - 0x126b - 0x27*j & 0xffff).to_bytes(2, 'little')
        prev = cipher
    print(f"[+] flag: {plain[:length].decode('ascii')}")


if __name__ == "__main__":
    main()
