#!/usr/bin/env python3
"""Leftover Sample - reference solver (Linux / WSL, needs gcc-multilib).

The checker leaks exactly one heap record per wrong run: the failure report for
the first mismatching position, filled in only after every other record was
wiped and freed. Its layout (24 bytes):

    char tag[8] = "REPORT1"; u32 pos; u32 got; u32 delta; u32 flags;

want = got ^ delta is the byte the checker expected at `pos`. The expected bytes
come from a keystream chained on the previous INPUT bytes, so `want` is only
meaningful when the prefix before `pos` is already correct - which is exactly
the case for the first mismatch. Append `want`, run again, repeat until nothing
leaks.

    python3 solve.py ./chall
"""
import os
import re
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "challenge", "chall"))

LEAK_HDR = re.compile(r"^\[leak\] (\d+) bytes @ (0x[0-9a-f]+)")
LEAK_ROW = re.compile(r"^\s+[0-9a-f]{4}:((?: [0-9a-f]{2})+)")


def build_tracer():
    so = os.path.join(tempfile.mkdtemp(), "leaktrace.so")
    subprocess.run(["gcc", "-m32", "-shared", "-fPIC", "-O2", "-w", "-o", so,
                    os.path.join(HERE, "leaktrace.c")], check=True)
    return so


def leaked_blocks(so, guess):
    env = dict(os.environ, LD_PRELOAD=so)
    p = subprocess.run([BIN], input=(guess + "\n").encode(), env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    blocks, cur = [], None
    for line in p.stderr.decode(errors="replace").splitlines():
        m = LEAK_HDR.match(line)
        if m:
            cur = bytearray()
            blocks.append(cur)
            continue
        m = LEAK_ROW.match(line)
        if m and cur is not None:
            cur += bytes(int(x, 16) for x in m.group(1).split())
    return blocks, p.stdout.decode(errors="replace")


def main():
    so = build_tracer()
    flag = ""
    while True:
        blocks, out = leaked_blocks(so, flag)
        recs = [b for b in blocks if len(b) == 24 and b.startswith(b"REPORT1\0")]
        if not recs:
            print(out.strip().splitlines()[-1])
            break
        pos, got, delta, flags = struct.unpack_from("<4I", recs[0], 8)
        want = got ^ delta
        assert pos == len(flag), (pos, flag)
        flag += chr(want)
        print("pos %2d want %r -> %s" % (pos, chr(want), flag))
    print("FLAG:", flag)


if __name__ == "__main__":
    main()
