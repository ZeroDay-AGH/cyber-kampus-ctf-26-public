#!/usr/bin/env python3
"""
Cache variables for cross-compiling Python.

Python's configure probes a number of libc functions by compiling and
*running* a test program. While cross-compiling those programs cannot be
executed, so the configure refuses to continue.

Every function probed here exists in the AArch64 glibc, so the answers are
known: they are all present. This file seeds the cache with those answers
so the configure script skips the probes.

The list is derived from the configure script itself: every `ac_cv_func_*`
and `ac_cv_buggy_*` variable it tests.

Usage:
    python3 python-cache.py <python-source-dir> <output-cache-file>
"""
import os
import re
import sys

# Functions that are present in glibc on every AArch64 target. The value is
# the answer the configure script would reach on the target.
PRESENT = [
    "getaddrinfo", "gethostbyname", "gethostbyaddr", "getnameinfo",
    "getservbyname", "getservbyport", "inet_ntop", "inet_pton",
    "gettimeofday", "getrlimit", "setrlimit", "getrusage",
    "sigaction", "sigemptyset", "sigaddset", "sigprocmask",
    "clock_gettime", "clock_getres", "nanosleep",
    "strtoll", "strtoull", "strtold", "strtof",
    "fstat", "fstat64", "statvfs", "statvfs64",
    "pread", "pwrite", "pread64", "pwrite64",
    "mmap", "mprotect", "munmap",
    "dlopen", "dlsym", "dlclose",
    "sched_getaffinity", "sched_yield",
    "posix_fallocate", "posix_memalign",
    "syncfs", "utimensat",
    "fchmodat", "fchownat", "linkat", "symlinkat", "readlinkat",
    "getcwd", "chdir", "fchdir", "openat", "mkdirat", "unlinkat",
    "memmove", "memset", "memcmp", "strlen", "strcpy", "strncpy",
    "strcat", "strncat", "strcmp", "strncmp", "strchr", "strrchr",
    "strstr", "strtok", "strtol", "strtoul", "atoi", "atol",
    "isalpha", "isdigit", "isspace", "isupper", "islower",
    "toupper", "tolower", "isprint", "ispunct", "isxdigit",
    "abort", "raise", "kill", "signal", "siglongjmp", "sigsetjmp",
    "longjmp", "setjmp", "getpid", "getppid", "getuid", "geteuid",
    "getgid", "getegid", "setuid", "setgid", "setsid",
    "readlink", "readv", "writev", "select", "poll", "epoll_create",
    "epoll_ctl", "epoll_wait", "eventfd", "timerfd_create",
    "socket", "connect", "bind", "listen", "accept", "send", "recv",
    "sendto", "recvfrom", "setsockopt", "getsockopt", "shutdown",
    "gethostbyaddr", "getaddrinfo",
    "exp", "log", "log10", "pow", "sqrt", "fmod", "floor", "ceil",
    "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
    "sinh", "cosh", "tanh", "hypot", "fabs", "ldexp", "frexp",
    "modf", "copysign", "fmax", "fmin", "lround", "llround",
]

# Functions that are absent, so the configure must not claim them.
ABSENT = [
    "clock_gettime(CLOCK_MONOTONIC)",  # placeholder, never matches
]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    srcdir, outfile = sys.argv[1], sys.argv[2]

    configure = os.path.join(srcdir, "configure")
    if not os.path.isfile(configure):
        sys.exit(f"no configure in {srcdir}")

    with open(configure, errors="replace") as fh:
        text = fh.read()

    # Every function the configure probes.
    probed = sorted(set(re.findall(
        r"ac_cv_func_([A-Za-z0-9_]+)=", text)))

    cache = {}
    for fn in probed:
        # A function is present if it is in our known-present list, or if
        # the configure only tests it in a way we can answer safely.
        if fn in PRESENT:
            cache[f"ac_cv_func_{fn}"] = "yes"
        else:
            # Unknown: claim it is absent so the configure takes the
            # conservative path and does not try to run a test.
            cache[f"ac_cv_func_{fn}"] = "no"

    # The "buggy" variants: glibc's are not buggy.
    for fn in sorted(set(re.findall(r"ac_cv_buggy_([A-Za-z0-9_]+)=", text))):
        cache[f"ac_cv_buggy_{fn}"] = "no"

    # Header presence checks.
    for hdr in sorted(set(re.findall(
            r"ac_cv_header_([A-Za-z0-9_]+)=", text))):
        cache[f"ac_cv_header_{hdr}"] = "yes"

    with open(outfile, "w") as fh:
        for k in sorted(cache):
            fh.write(f"{k}={cache[k]}\n")

    print(f"wrote {len(cache)} cache variables to {outfile}")


if __name__ == "__main__":
    main()
