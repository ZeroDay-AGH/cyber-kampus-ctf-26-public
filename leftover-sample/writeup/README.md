# Leftover Sample — writeup

## Recon

```console
$ file chall
chall: ELF 32-bit LSB executable, Intel i386, dynamically linked, stripped
$ objdump -d chall | awk -F'\t' '/^ /{split($3,a," "); print a[1]}' | sort | uniq -c | sort -rn | head -3
  27602 mov
    640 movl
     67 jmp
$ echo test | ./chall
== MedBay sample integrity checker ==
sample> sample rejected.
```

This is a movfuscated checker. Its imports are `fgets`, `malloc`, `free`, `printf`, `fflush` and `sigaction`.
`strings` shows `TRACE01` and `REPORT1` tags but no flag.

## Dead ends

* **Instruction counting**: the classic movfuscator crackme trick is `perf stat -e instructions`,
  or a Pin or valgrind `lackey` instruction count, while bruting one byte at a time. Here the count
  is identical for every wrong input. The checker does constant work and has no data-dependent branches.
* **Static**: demovfuscator recovers the control flow, but the expected bytes are not stored
  anywhere. They are decrypted at runtime by a keystream chained on the previous *input* bytes,
  and that arithmetic is all mov-table lookups.
* **Reading the heap during the check**: there is one 24-byte `TRACE01` record per sample
  byte, but a breakpoint on `free()` shows only `{pos, got}` in them. There is no expected byte
  and no verdict, so nothing to learn while the records are alive.
* **Tracing function calls**: the binary still has a small call graph (real `jmp` calls),
  but the only helpers are SHA-256, a tag copy, a record wipe and a stack scrub. Their arguments
  are pointers and the input length. The keystream, the compare and the report are all
  inlined into `main`'s mov stream.

## The leak

`ltrace` shows something odd about the heap. There are 41 `malloc(24)` and 41 `free` calls,
but the last free is `free(nil)`, and one of the returned pointers is never passed to `free`:

```console
$ echo test | ltrace -e malloc+free ./chall 2>&1 | grep -v SIG | tail -3
chall->free(0x9127530)                           = <void>
chall->free(nil)                                 = <void>
sample rejected.
```

valgrind confirms it:

```console
$ echo test | valgrind --leak-check=full ./chall
==1== 24 bytes in 1 blocks are definitely lost in loss record 1 of 1
==1==    at 0x4040660: malloc (vg_replace_malloc.c:381)
==1==    by 0x8070A38: ??? (in ./chall)
```

(On 64-bit Ubuntu, valgrind needs `libc6-dbg:i386`; an `i386/debian` container works out of the box.)

The block only gets interesting **after** the check is over, so look at it at exit. You can
do that with valgrind's gdbserver:

```console
$ echo 'zeroday{m0v_' > in.txt
$ valgrind -q --vgdb=yes --vgdb-stop-at=exit ./chall < in.txt &
$ gdb -q -batch -ex 'target remote | vgdb' \
      -ex 'monitor leak_check full definite' -ex 'monitor block_list 1'
==1== 0x4385430[24]
$ ... -ex 'x/24xb 0x4385430'
0x4385430:  0x52 0x45 0x50 0x4f 0x52 0x54 0x31 0x00    "REPORT1\0"
0x4385438:  0x0c 0x00 0x00 0x00 0x00 0x00 0x00 0x00    pos = 12, got = 0
0x4385440:  0x30 0x00 0x00 0x00 0x01 0x00 0x00 0x00    delta = 0x30, flags = 1
```

You can also use a small `LD_PRELOAD` malloc/free tracker that hexdumps whatever is still
live at exit ([`leaktrace.c`](leaktrace.c)).

> Gotcha: a movfuscated `_start` never calls `__libc_start_main`, so `.fini_array` /
> `__attribute__((destructor))` of preloaded libraries never runs. Register the
> report with `atexit()` from a constructor.

```console
$ gcc -m32 -shared -fPIC -o leaktrace.so leaktrace.c
$ echo | LD_PRELOAD=./leaktrace.so ./chall
[leak] 24 bytes @ 0xa46b050 (alloc from 0x8070a38)
  0000: 52 45 50 4f 52 54 31 00 00 00 00 00 00 00 00 00  |REPORT1.........|
  0010: 7a 00 00 00 01 00 00 00                          |z.......|
$ echo AAAA | LD_PRELOAD=./leaktrace.so ./chall
  0000: 52 45 50 4f 52 54 31 00 00 00 00 00 41 00 00 00  |REPORT1.....A...|
  0010: 3b 00 00 00 01 00 00 00                          |;.......|
```

The leaked block is the failure report for **the first wrong position**. It is the
`TRACE01` record of that position, rewritten as `REPORT1` right before exit:
`{pos, got, delta, flags}`. Comparing runs (`0x00 ^ 0x7a = 'z'`, `0x41 ^ 0x3b = 'z'`) shows
that `delta = wanted ^ got`, so `want = got ^ delta`. Each expected byte depends on all previous
input bytes, so `want` is only correct when the prefix is correct. For the first mismatch,
that is always the case.

## Solve

Append `want`, run again, and repeat until nothing leaks ([`solve.py`](solve.py)):

```console
$ python3 solve.py ./chall
pos  0 want 'z' -> z
pos  1 want 'e' -> ze
...
pos 39 want '}' -> zeroday{m0v_0nly_but_th3_h34p_r3m3mb3rs}
sample> sample verified. welcome back, crewmate.
FLAG: zeroday{m0v_0nly_but_th3_h34p_r3m3mb3rs}
```

This takes 40 runs, one per byte, with no brute force.

## What the source looks like

```c
for (i = 0; i < FLAG_LEN; i++) {
    r = malloc(sizeof *r);             /* one trace record per position: {pos, got} only */
    KEYBYTE(want, s, i);               /* macro: keystream chained on the INPUT */
    want = CT[i] ^ want;
    ...
    first = SEL(newfirst, i, first);   /* branch-free: remember the first mismatch */
    fwant = SEL(newfirst, want, fwant);
    CHAIN_STEP(s, got, i);
}
failed = recs[first];
for (i = 0; i < FLAG_LEN; i++) {       /* wipe + free everything else; the handed-off */
    victim = SEL(i == first, spare, recs[i]); /* slot frees a spare, so the call */
    wipe_rec(victim); free(victim);    /* sequence is identical for every input */
}
... sha256(sample) == SHA_DIGEST ...   /* final gate */
REPORT_FAILURE(failed, fwant);         /* writes REPORT1 + delta, "takes ownership", TODO: free */
exit(diff != 0);
```

## Flag

`zeroday{m0v_0nly_but_th3_h34p_r3m3mb3rs}`
