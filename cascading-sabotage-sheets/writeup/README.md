# Cascading Sabotage Sheets writeup

The Electrical panel asks for a 16-character access code. The checker is an
8086 program running inside [x86CSS](https://lyra.horse/x86css/), a CPU written
in CSS; JavaScript only feeds the input in and ticks the clock. Every instance
has its own code, and the flag is encrypted under it.

```bash
python3 get_exe.py https://YOUR-INSTANCE/ --elf32   # 1. page -> panel.com (+ panel32.elf for IDA)
objdump -D -b binary -m i8086 --adjust-vma=0x100 panel.com   # 2. read the checker (or F5 on panel32.elf)
python3 decrypt.py panel.com                    # 3. -> maintenance code + flag
```

## 1. Get the binary

The ROM is in the page, but not as bytes. Each byte is split into a high and a
low nibble stored in two banks of opaque `--w...` properties
(`style[data-bank="a"]`, `style[data-bank="b"]`). In `style[data-cpu]`, the
memory cells are defined as `--__1m256: --bus(0);`, `--__1m257: --bus(1);`, …
and `--bus(i)` picks one slot from each bank and removes a byte whitening:

```text
hi   = bank_a[(A*i + B) % 1024]
lo   = bank_b[(C*i + D) % 1024]
byte = ((16*hi + lo - (S*i + T) % 256) * INV) % 256      # constants differ per instance
```

Two traps: each bank declares its properties three times (`:root` and
`.cpu[data-maintenance=offline]` are decoys, the live CPU inherits
`.ship .rom` from the `harness` layer), and the banks are padded, so the ROM
length is the highest `--bus(i)` index used. [`get_exe.py`](get_exe.py) does all
of this from a URL or a saved page.

**From the JS debugger instead:** the browser already decodes the ROM to run it.
Paste [`get_exe.js`](get_exe.js) into the DevTools console on the panel; it reads
`--__1m<0x100+i>` from `.rom`'s computed style and downloads the same
`panel.com`.

The result is raw 16-bit code loaded at `0x100`, the same layout as a DOS
`.COM` file: open it as **8086, base 0x100** (objdump as above, or IDA/Ghidra).

**Pseudo-C in IDA:** IDA loads `panel.com` but Hex-Rays has no 16-bit decompiler,
so F5 fails. `get_exe.py --elf32` additionally writes `panel32.elf`: it follows
the real jumps from `0x100` (skipping the decoy bytes), re-assembles every
instruction as 32-bit code with the same 16-bit operands (`[bp+si+16]` becomes
`[ebp+esi+16]`, with all registers zeroed first), and links the original ROM and
memory at their real addresses. Needs binutils (`objdump`, `as`, `ld`); without
them, paste [`get_exe_32.js`](get_exe_32.js) into the DevTools console instead,
which does the same translation with a small built-in 8086 decoder and downloads
`panel32.elf`. Hex-Rays
then decompiles `start` at `0x10000` into the dispatcher loop with the round,
compare and decryption code inline; indices like `v2[656]` are word offsets, so
`656*2 = 0x520`. Ghidra can decompile `panel.com` directly as
`x86:LE:16:Real Mode`.

## 2. Find the decryption function

The entry point is `mov bp, imm16`; BP points at the constant records, and
everything else is relative to it. There are no symbols, and some branches jump
over bytes that disassemble as misleading calls, so follow real jumps. A
dispatcher in DX (`0x61d3`, `0xb42e`, `0x37a9`, `0xec05`, `0x8f72`) runs the
phases: read input, set up a round, transform, compare, decrypt.

Memory the program uses:

| Address | Meaning |
| --- | --- |
| `0x2101` / `0x2102` | input submitted / length (must be 16) |
| `0x2110..0x211f` | input bytes |
| `0x500..0x50f` | copy of the original input (kept for decryption) |
| `0x520`, `0x540` | round input / output |
| `0x560..` | decrypted flag, shown by the CSS |
| `0x5b0` | status: 1 running, 2 denied, 3 granted |

The input is 8 little-endian words. Each of the two rounds reads a 50-byte
record at `BP + 50*r` (BP advances by 50 per round):

| Offset | Words | Stored as |
| --- | --- | --- |
| `+0` | 8 | output slot × 2, `^ 0xa7a7` |
| `+16` | 8 | mask, `^ 0x6d6d` |
| `+32` | 8 | addend, `+ 0x3737` |
| `+48` | 1 | chaining seed, `^ 0xd3d3` |

and one round is

```python
prev = seed
for j in range(8):
    prev = (rol16(x[j] ^ prev ^ mask[j], 3) + addend[j]) & 0xffff
    out[slot[j]] = prev
```

After round 2 the output is compared with 8 target words at `BP0 + 100`
(`^ 0x5151`). The comparison ORs all differences together, so there is no
prefix oracle. Then the **decryption function** runs. It reads the flag length
(`+116`), word count (`+118`), cipher seed (`+120`) and ciphertext (`+122`), and
uses the *original* input words from `0x500` as the key:

```python
prev = cipher_seed
for j, c in enumerate(ciphertext):
    plain[j] = ((c ^ prev ^ rol16(key[j % 8], 3)) - 0x126b - 0x27*j) & 0xffff
    prev = c
```

Because the key is the real input, patching the compare branch to "granted"
just decrypts garbage. The code itself has to be recovered.

## 3. Reverse the encryption

Every step of a round is invertible: subtract the addend, rotate right by 3,
XOR the previous output and the mask, and undo the slot permutation. Starting
from the target words, undo round 2 and then round 1 to get the eight input
words. Those words are the maintenance code (16 uppercase hex characters) and
also the decryption key. [`decrypt.py`](decrypt.py) does both:

```text
$ python3 decrypt.py panel.com
[+] maintenance code: DD72306CD6249A42
[+] flag: zeroday{so_this_is_how_edge_computing_works_huh}
```

You can also type the code into the panel and press Enter: the CSS CPU runs the
same check (about 900 instructions, a minute or so) and prints the flag.
