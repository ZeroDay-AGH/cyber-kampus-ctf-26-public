#!/usr/bin/env python3
"""
Patch socat's configure so it can be cross-compiled.

socat works out which C types are equivalent by compiling and *running*
small test programs. Those programs cannot run on the host when they are
AArch64 binaries, so the configure script aborts with "cannot run test
program while cross compiling".

The fix has two parts:

  1. The guard that aborts is skipped when SOCIAT_RUNNER is set, because a
     runner means the test programs *can* be executed.
  2. The test program is launched through $SOCIAT_RUNNER, which is a
     wrapper that runs the AArch64 binary under qemu-user.

The answers the test programs give depend only on the target ABI, so
running them under qemu produces exactly the values a native build would.

Usage:
    python3 patch-socat.py <path-to-configure>
"""
import os
import re
import sys


RUN_OLD = "ac_try='./conftest$ac_exeext'"
RUN_NEW = "ac_try='${SOCIAT_RUNNER:-} ./conftest$ac_exeext'"

# The guard that aborts a cross-compile looks like this, but the
# indentation varies between call sites, so it is matched with a
# regular expression rather than literally.
GUARD_RE = re.compile(
    r'^(?P<indent>[ \t]*)if test "\$cross_compiling" = yes; then :$',
    re.M)

GUARD_REPL = r'\g<indent>if test "$cross_compiling" = yes && test -z "$SOCIAT_RUNNER"; then :'

# Modern C++ rejects assigning through the const pointer returned by
# strchr(). socat does this in filan.c. Use a mutable pointer instead.
FILAN_OLD = "if (strchr(s, '\\n'))  *strchr(s, '\\n') = '\\0';"
FILAN_NEW = ("{ char *_nl = (char *)strchr(s, '\\n');"
             " if (_nl)  *_nl = '\\0'; }")

# Other sources that trip the same const-correctness check.
CONST_OLD = "if (strchr(s, '\\n'))  *strchr(s, '\\n') = '\\0';"


def patch_file(path, replacements):
    """Apply (old, new) replacements to a file. Returns the count changed."""
    with open(path, errors="replace") as fh:
        text = fh.read()
    total = 0
    for old, new in replacements:
        if old in text:
            total += text.count(old)
            text = text.replace(old, new)
    if total:
        with open(path, "w") as fh:
            fh.write(text)
    return total


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    configure = sys.argv[1]
    srcdir = os.path.dirname(configure)

    with open(configure, errors="replace") as fh:
        text = fh.read()

    if "SOCIAT_RUNNER" in text:
        print("configure already patched")
    else:
        runs = text.count(RUN_OLD)
        if not runs:
            sys.exit(f"could not find the test-program run line in {configure}")
        text = text.replace(RUN_OLD, RUN_NEW)
        text, guards = GUARD_RE.subn(GUARD_REPL, text)
        with open(configure, "w") as fh:
            fh.write(text)
        print(f"patched {configure}: {runs} run site(s), {guards} guard(s)")

    # The const-correctness fix in the C++ sources.
    for name in ("filan.c",):
        path = os.path.join(srcdir, name)
        if os.path.isfile(path):
            n = patch_file(path, [(FILAN_OLD, FILAN_NEW)])
            if n:
                print(f"patched {name}: {n} site(s)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
