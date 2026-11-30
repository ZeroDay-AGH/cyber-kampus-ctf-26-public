#!/bin/sh
# Run an AArch64 program through qemu-user.
#
# socat's configure compiles and *runs* a set of small test programs to
# work out which C types are equivalent. That cannot work while
# cross-compiling, because the host cannot execute the AArch64 result.
#
# This wrapper makes the test programs runnable: socat's configure uses
# it as the "compiler that can run programs", so the checks execute
# correctly and the cache is filled with the right answers for the target
# ABI.
exec qemu-aarch64 -L /usr/aarch64-linux-gnu "$@"
