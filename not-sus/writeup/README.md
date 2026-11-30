# !sus — writeup

## Overview

The program asks for a name and reads it with `scanf("%s", s.name)`, with no length limit. `name` sits in a
struct right before two integers:

```c
struct scan {
    char name[32];            // rbp-0x40
    unsigned int access_code; // rbp-0x20  (initially 0x00000000)
    unsigned int body_status; // rbp-0x1c  (initially 0x00a1173e)
    char notes[16];
};
```

The flag is printed when `access_code == 0x73757321` (commented `// "sus!"` in the source) **and**
`body_status == 0xdeadb0d1`. After every scan the program prints both fields in hex plus a separate message
for each, so players immediately see the effect of their input.

Protections: no canary, no PIE (neither matters here, the return address is never touched).

## Solution

1. Enter a long name (e.g. 40×`A`) → `Access code : 0x41414141`. The input spills into the variable after the
   buffer.
2. Find the offset: `name` is 32 bytes, so input bytes 33–36 land in `access_code` and 37–40 in `body_status`.
3. `access_code`: `0x73757321` is ASCII `s u s !` (the comment says so), so the natural first try is `sus!` →
   the program shows `0x21737573` but expects `0x73757321`, the bytes are reversed. x86-64 is **little endian**:
   the least significant byte (`0x21` = `!`) is stored at the lowest address. The correct input is `!sus`.
   This part can be done by hand over ncat.
4. `body_status`: `0xdeadb0d1` is the non-printable bytes `d1 b0 ad de`, which cannot be typed on a keyboard,
   so a script is needed (`p32()` from pwntools packs a number into 4 little-endian bytes).

```python
payload = b"A" * 32 + b"!sus" + p32(0xdeadb0d1)
```

Full script: [`solve.py`](solve.py). Run it from `writeup/`: `python3 solve.py` (local binary) or
`python3 solve.py REMOTE` (for an instance set `HOST`, `PORT = 443` and `SSL = True` in the script).

Flag: `zeroday{l1ttl3_3nd14n_1s_k1nd4_sus}`

## Notes for organizers

### What to explain

- **The stack and local variables**: a function's variables sit next to each other in memory. A buffer is
  just a chunk of memory; `scanf("%s")` does not know where it ends and keeps writing.
- **Little endian**: the number `0x73757321` ("sus!") is stored as the bytes `21 73 75 73`, i.e. `!sus`.
  Worth showing in gdb: `x/4bx &s.access_code` vs `x/wx &s.access_code`.
- **Why pwntools**: you cannot type the byte `0xd1`. `p32(x)` turns a number into 4 LE bytes.
- **Null terminator** (fun fact): after 36 bytes of input `body_status` changes from `0x00a1173e` to
  `0x00a11700`, because `scanf` appended a `\0` after the string.

```
lower addresses
 rbp-0x40  +------------------------+
           | name[32]               |  <- input goes here
 rbp-0x20  +------------------------+
           | access_code  (4 B)     |  <- "!sus"
 rbp-0x1c  +------------------------+
           | body_status  (4 B)     |  <- d1 b0 ad de
 rbp-0x18  +------------------------+
           | notes[16] ...          |
           | saved rbp, ret addr    |
higher addresses
```

### Hints (gentlest first)

1. "What happens if you give it a really long name? Look at `Access code`."
2. "How many bytes is `name`? Which byte of your input ends up in `access_code`? Type `sus!` and compare the
   value with the expected one."
3. "The CPU stores numbers backwards (little endian). You can't type the second value by hand, use
   `p32(0xdeadb0d1)` in pwntools."

### Common problems

- Typing `sus!` (as in the comment): this is the point of the challenge, let them notice the reversal.
- Building the payload from `str` instead of `bytes` in Python 3 (`"A"*32 + p32(...)` → `TypeError`).
- Whitespace in the payload: `scanf("%s")` stops reading at whitespace.
- A very long payload (hundreds of bytes) does no harm: `main` ends with `exit(0)` instead of `return`, so
  the overwritten return address is never used (this also rules out a ret2win shortcut). Exactly 40 bytes are
  enough.
- The instance is behind TLS: `ncat --ssl <host> 443`, in pwntools `remote(host, 443, ssl=True)`.
