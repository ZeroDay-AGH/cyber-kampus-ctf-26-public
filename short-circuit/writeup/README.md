# Short Circuit — writeup

## Overview

The panel has 4 wires stored in an array on the stack of `fix_wiring()`:

```c
unsigned long wires[4] = { 0xff0000, 0x0000ff, 0xffff00, 0xff00ff };
```

The menu lets you read (`Inspect wire`) and write (`Connect wire`) any `wires[idx]`. The banner says
"Wires 0-3", but the index is never checked (**out-of-bounds read/write**). Values are entered in hex and
always overwrite the full 8 bytes. `Close panel` makes the function `return`.

The binary contains `reroute_power()`, which prints the flag, but nothing ever calls it.

Protections: no canary, **PIE enabled**, so the binary is loaded at a random base and `nm` only shows offsets:

| symbol | offset |
|--------|--------|
| `reroute_power` | `0x12f1` |
| return address into `main` (after `call fix_wiring`) | `0x1677` |

(Offsets are from the current build and may change after recompiling.)

Stack frame of `fix_wiring()`:

| index | address | contents |
|-------|---------|----------|
| 0–3 | `rbp-0x20` … `rbp-0x8` | wires |
| 4 | `rbp` | saved `rbp` (`0x7ffd...`) |
| 5 | `rbp+0x8` | **return address** into `main` (`0x55..........677`) |

## Solution

1. `Inspect wire` for 4, 5, 6… → index 5 returns something like `0x55d3a1b2c677`. With PIE, code addresses
   start with `0x55`/`0x56` and the last 3 hex digits match an offset from `objdump -d chall`: `0x1677` is
   the instruction right after `call fix_wiring` in `main`, i.e. the return address.
2. Compute the address of `reroute_power`. Two ways:
   - **Offsets**: `base = leak - 0x1677`, `reroute_power = base + 0x12f1`. In pwntools:
     `elf.address = leak - 0x1677`, then `elf.sym.reroute_power`.
   - **Last 3 digits**: ASLR never randomizes the lowest 12 bits (offset within a 0x1000 page), and both
     addresses are in the same page (`0x1xxx`). So take the leak and replace `677` with `2f1`:
     `0x55d3a1b2c677` → `0x55d3a1b2c2f1`. No math needed.
3. `Connect wire` → `5` → the computed address.
4. `Close panel` → `ret` jumps into `reroute_power()` → flag.

It can be solved entirely by hand over ncat:

```
> 1
Wire #: 5
wire[5] = 0x55d3a1b2c677
> 2
Wire #: 5
Connect to (hex): 55d3a1b2c2f1
> 3
```

Full script: [`solve.py`](solve.py). Run it from `writeup/`: `python3 solve.py` (local binary) or
`python3 solve.py REMOTE` (for an instance set `HOST`, `PORT = 443` and `SSL = True` in the script).

Flag: `zeroday{wr0ng_w1r3_r1ght_addr3s5}`

## Notes for organizers

### What to explain

- **Arrays have no bounds**: `wires[idx]` is just `*(wires + idx*8)`. C does not check the index, so
  `wires[5]` reads/writes 40 bytes past the start of the array.
- **Stack frame and return address**: `call` pushes the address of the next instruction, `ret` pops it and
  jumps there. Whoever controls that value controls where the program goes next (ret2win).
- **PIE / ASLR**: the whole binary is shifted by a random base on every run, but the distance between any two
  functions stays the same. One leaked code address gives you every other address. That's why `nm` shows
  small numbers like `0x12f1`: they are offsets, not real addresses.
- **Page offset**: the base is always page-aligned (multiple of `0x1000`), so the last 3 hex digits of an
  address never change. Run the binary a few times and inspect wire 5 to show it: the beginning changes,
  `...677` stays.
- Show it in gdb (pwndbg/gef): `piebase`, break before the `ret` of `fix_wiring`, `x/6gx $rbp-0x20`.

```
lower addresses
 rbp-0x20  +--------------------+
           | wires[0]  red      |
           | wires[1]  blue     |
           | wires[2]  yellow   |
           | wires[3]  pink     |
 rbp       +--------------------+
           | wires[4]  saved rbp|
 rbp+0x8   +--------------------+
           | wires[5]  RET ADDR |  <- leak it, then write base + 0x12f1 here
           +--------------------+
higher addresses
```

### Hints (gentlest first)

1. "The banner says the wires are 0-3. What happens if you inspect wire 4 or 5?"
2. "One of those values looks like an address inside the program. Compare its last digits with
   `objdump -d chall`. Why does `nm` show such small addresses?"
3. "It's the return address of `fix_wiring`. Subtract its offset to get the base, add the offset of
   `reroute_power`, write it into wire 5 and close the panel."

### Common problems

- Writing the address from `nm` directly (`12f1`): with PIE that's only an offset, the program crashes.
- Entering the address in decimal: the program reads hex (with or without `0x`).
- Reusing a leak from a previous connection: the base changes on every run, leak and write must happen in
  the same session.
- Looking for a buffer to overflow: there is no overflow here, just a write to a chosen index. A payload like
  `A*72 + address` does nothing.
- Forgetting `Close panel`: the return address is only used when `fix_wiring` returns.
- Negative indexes work too (`wires[-1]` reads the stack below the array). Harmless, still a good OOB example.
- Fun fact about stack alignment (`movaps` in `system()`): it doesn't happen here because `reroute_power` uses
  `open/read/write`. If someone asks why other ret2win challenges need an extra `ret` gadget, that's why.
- The instance is behind TLS: `ncat --ssl <host> 443`, in pwntools `remote(host, 443, ssl=True)`.
