# Leftover Sample — organizer notes

The participant-facing title and description are in [`../README.md`](../README.md).

| | |
| --- | --- |
| category | rev (side channel), medium |
| map | `map:med-sample` (MedBay · Inspect Sample) |
| type | files only — players download one binary, no instance |
| flag | `zeroday{m0v_0nly_but_th3_h34p_r3m3mb3rs}` (`src/flag.txt`, baked into the binary) |

A flag checker compiled with the [M/o/Vfuscator](https://github.com/xoreaxeaxeax/movfuscator)
(i386 ELF, computation is only `mov`). The check is a **chained-keystream compare**
(each expected byte is `CT[i] ^ keystream`, and the keystream is chained on the
previous *input* bytes) **and** a **SHA-256** gate over the whole sample.

The side channel is a **heap leak**, not timing or resource usage:

* every compared position gets a 24-byte heap trace record
  `{ "TRACE01", pos, got, delta = 0, flags = 0 }`. It holds no expected byte and no
  verdict, so dumping the heap while the check runs (e.g. a breakpoint on `free()`)
  gives nothing;
* every record except the **first mismatch** (plus a spare used in its slot) is wiped
  and freed;
* only after that, and after the SHA-256 gate, does `report_failure()` turn the
  first-mismatch record into `{ "REPORT1", pos, got, delta = want ^ got, flags = 1 }`.
  It "takes ownership" but was never finished, so the record is never freed.

So each wrong run leaks exactly one block, and `got ^ delta` is the next correct flag
byte. It is only meaningful for a correct prefix, which the first mismatch always has.
The wanted byte reaches the heap only in that leaked block, right before exit.
valgrind reports `definitely lost: 24 bytes in 1 blocks`. Dumping the block at exit
(vgdb/gdb, an `LD_PRELOAD` malloc tracker, …) and walking the flag one byte per run
gives the flag in 40 runs. See [`writeup/README.md`](../writeup/README.md).

### Hardening after blind playtests

Agents that had only the binary playtested it, without the challenge description. The
first two found unintended shortcuts, and both are now closed:

1. **Heap during the check.** v1 stored `want` and `verdict` in every record and used
   `strcpy` for the tag. The playtester broke on the first `free()` and read all 40 live
   records in about 2.5 minutes, without ever noticing the leak. Now records carry only
   `{pos, got}`. The tag is copied byte-wise, so ltrace shows just 41 × `malloc(24)` / `free`,
   the last one `free(nil)`.
2. **Helper-call arguments.** The `--no-mov-flow` build keeps a readable call graph (real
   `jmp` calls and returns). In v2, `nz()`, `sel()`, `keybyte()` and `chain_step()` were functions.
   The playtester broke on `nz()` and read `want ^ got` from its argument, one byte per run.
   It needed gdb call tracing, about 25 tool calls. Now everything that touches the chain
   state or an expected byte is a macro (`NZ`, `SEL`, `LT31`, `KEYBYTE`, `CHAIN_STEP`,
   `REPORT_FAILURE`). The only internal functions left are `sha256_block`, `sha256_sample`,
   `set_tag`, `wipe_rec` and `scrub_stack`. A gdb trace of every call's arguments, on an
   unstripped build with an all-`A` input, finds no secret-derived value.

3. **Playtest 3 (current build) did a full lift; no shortcut.** Instruction counting failed
   again, and so did function-argument tracing. The playtester recovered the algorithm by
   tracing movfuscator's shared ALU scratch slots: a breakpoint on every read of the result
   slot, printing operands A and B. That gave an op-level trace of the keystream and chain,
   which it reimplemented in Python. It took about 41 tool calls (an estimated 45–60 minutes
   for a strong player). It never noticed the leak, because it assumed the wiped nodes only
   mirrored the input. That is the intended trade-off: notice the leak and it's 40 easy runs,
   or miss it and you have to lift movfuscated code. The real description's "cleans up after
   itself. Mostly." points at the leak. Lifting movfuscator's ALU slots is a property of
   movfuscator itself and can't be prevented without changing the compiler.

Also fixed: movfuscator's crt always exited with status 1. The checker now calls
`exit(diff != 0)` itself, so the status is 0 when the flag is accepted. That is not an
oracle beyond the final verdict.

Why the usual movfuscator solves do not work:

* **instruction counting** (`perf stat`, Pin): the checker is written branch-free
  (comparisons are arithmetic masks, selects instead of `if`), the malloc/free
  calls are identical for every input, and all loops have constant trip counts.
  `src/check_flow.sh` logs every executed translation block under `qemu-i386` and
  confirms the block sequence of the main executable is **bit-identical for every
  wrong input**; only the final verdict differs (1 block).
* **static extraction**: the expected bytes never exist in the binary; recovering
  them statically means reversing the movfuscated keystream/chain (demovfuscator
  helps with control flow, not with mov-encoded arithmetic).

## Layout

```text
leftover-sample
├── challenge/chall      player handout (stripped, movfuscated, no flag string)
├── release/leftover-sample.zip   the same handout, zipped
├── src/
│   ├── README.md        these notes
│   ├── chall.c          checker source (C89 — lcc)
│   ├── gen.py           flag.txt -> params.h (CT[], SEED, SHA-256)
│   ├── build.sh         build + strip + copy to challenge/
│   ├── check_flow.sh    organizer check: no control-flow / instruction-count oracle
│   ├── flag.txt
│   └── chall, params.h  build outputs
├── writeup/
│   ├── README.md
│   ├── leaktrace.c      LD_PRELOAD leak monitor (hexdumps unfreed blocks at exit)
│   └── solve.py         leak-walk solver
├── README.md            title + description for participants
└── kona.yaml            files challenge (attaches challenge/)
```

## Build (WSL / Linux)

Toolchain (one time). movfuscator's lcc does not compile with GCC ≥ 14 defaults
(C23), so build it through a `gnu89` wrapper:

```sh
sudo apt install gcc-multilib qemu-user        # qemu-user only for check_flow.sh
mkdir -p ~/movbuild/ccwrap && cd ~/movbuild
printf '#!/bin/sh\nexec gcc -std=gnu89 -w "$@"\n' > ccwrap/cc && chmod +x ccwrap/cc
git clone https://github.com/xoreaxeaxeax/movfuscator && cd movfuscator
PATH=$HOME/movbuild/ccwrap:$PATH ./build.sh
```

Challenge:

```sh
cd src
./build.sh                 # default: --no-mov-flow (valgrind can run it)
MOVFLOW=1 ./build.sh       # alternative: signal-driven mov-flow (valgrind cannot)
./check_flow.sh ./chall    # all wrong inputs must share one seq hash
python3 ../writeup/solve.py ./chall
```

`build.sh` pins `SEED=0x7a3c91d5` so the handout is reproducible; change it to re-key
the chain. Changing the flag only needs `src/flag.txt` + `./build.sh`. `build.sh` also
refreshes `../challenge/chall` and `../release/leftover-sample.zip`.

### Build modes

| | default (`--no-mov-flow`) | `MOVFLOW=1` |
| --- | --- | --- |
| dispatcher | real `jmp`/`jl` (constant-trip loops only) | `mov` + SIGILL/SIGSEGV handlers |
| valgrind | works (`definitely lost: 24 bytes`) | VEX dies: `unhandled instruction bytes`, then runs garbage |
| leak via `LD_PRELOAD` / gdb | works | works |
| constant flow (`check_flow.sh`) | yes | yes |

The default lets the obvious tool (valgrind) find the leak. `MOVFLOW=1` is a harder
variant where players have to build their own leak monitor.

## Verified

* correct flag → `sample verified. welcome back, crewmate.`; anything else → `sample rejected.`
* `check_flow.sh`: both modes, all wrong inputs give the same block sequence
  (`9228` blocks default / `336285` mov-flow), the correct flag differs by 1 block.
* `writeup/solve.py` recovers the flag from the handout in 40 runs (~2 s), both modes.
* valgrind 3.19 (i386 Debian bookworm container): `definitely lost: 24 bytes in 1 blocks`,
  nothing reachable. The `LD_PRELOAD` tracker dumps `REPORT1 pos=0x0c got=0 delta=0x30`
  for `zeroday{m0v_`.
* A gdb breakpoint on the first `free()` (playtest 1's route) sees only
  `TRACE01 {pos, got, 0, 0}` records: no expected byte and no verdict on the heap.
* Breakpoints on every internal function (playtest 2's route), traced on an unstripped
  build with an all-`A` input: 86 calls, and no argument equals a secret-derived value.
* Exit status: 0 for the flag, 1 otherwise.
* Handout sha256 `641cfcb78b9b6be43aa0321a8d9ff7f6f3fd4b9786d08e1a997ef22b5f6c963c`.

## Notes for players' environments

* The binary is i386 and dynamically linked: needs `libc6:i386` / multilib to run.
* valgrind on a 64-bit Ubuntu needs `libc6-dbg:i386` (i386 architecture enabled),
  otherwise it stops with the `strlen` redirection error; an `i386/debian` container
  works out of the box.
* movfuscator's `_start` never calls `__libc_start_main`, so ld.so's `_dl_fini` is not
  registered and **`__attribute__((destructor))` in an `LD_PRELOAD` library never runs**.
  `exit()` still runs `atexit()` handlers — register the report from a constructor
  (as `writeup/leaktrace.c` does).
