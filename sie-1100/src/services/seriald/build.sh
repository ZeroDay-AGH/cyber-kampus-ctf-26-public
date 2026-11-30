#!/bin/sh
# Build seriald for the converter appliance.
#
# Build configuration notes (organizer-only, see ../../plan.md):
#
#   -fno-pie -no-pie   Non-PIE, so the binary loads at a fixed address and
#                      libc symbols resolve without an information leak.
#   -fno-stack-protecto
#                      No stack canary, so the overflow does not need a leak
#                      to succeed.
#
# Both changes are deliberate and apply to seriald ONLY. Nothing else in the
# image is weakened. NX stays enabled, so stage 2 is a ROP chain that reuses
# existing code in the binary and libc.
#
# The build is dynamic against glibc: stage 2 is ret2libc.
#
# Usage: ./build.sh [output-dir]
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
BUILD_DIR=${BUILD_DIR:-"$ROOT/build"}
case "$BUILD_DIR" in /*) ;; *) BUILD_DIR="$ROOT/$BUILD_DIR" ;; esac
OUT=${1:-"$BUILD_DIR/services/seriald"}

CROSS=${CROSS:-aarch64-linux-gnu-}
CC="${CROSS}gcc"

mkdir -p "$OUT"

CFLAGS="-O1 -g -std=gnu11 -Wall -Wextra \
-fno-pie -no-pie -fno-stack-protector \
-fno-builtin-strcpy -fno-builtin-memcpy \
-D_FORTIFY_SOURCE=0 \
-Wl,-z,noexecstack"

LDFLAGS="-Wl,-z,lazy"

# shellcheck disable=SC2086
"$CC" $CFLAGS -o "$OUT/seriald" "$HERE/src/seriald.c" $LDFLAGS

echo "built: $OUT/seriald"
file "$OUT/seriald" || true

# ---------------------------------------------------------------------------
# setuidgid - privilege-drop helper for the init script.
#
# The initramfs BusyBox has no usable setpriv (its applet only knows
# --nnp/--no-new-privs) and no su applet, so the appliance needs its own
# way to start the unprivileged services under their own accounts.
#
# It is built WITHOUT the seriald-specific hardening flags: it is an
# ordinary helper, and the stack-protector/PIE choices apply to the
# challenge binary only.
# ---------------------------------------------------------------------------
"$CC" -O2 -std=gnu11 -Wall -Wextra -o "$OUT/setuidgid" "$HERE/src/setuidgid.c"

echo "built: $OUT/setuidgid"
file "$OUT/setuidgid" || true
