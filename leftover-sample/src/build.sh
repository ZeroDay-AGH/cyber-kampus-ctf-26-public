#!/bin/sh
# Build the movfuscated checker. Run in Linux/WSL.
#   MOVCC=/path/to/movfuscator/build/movcc ./build.sh
# Output: src/chall (organizer copy), ../challenge/chall (player handout) and
# ../release/leftover-sample.zip (the same handout, zipped).
set -eu
cd "$(dirname "$0")"
MOVCC="${MOVCC:-$HOME/movbuild/movfuscator/build/movcc}"

# fixed seed -> reproducible handout; change it (or unset) to re-key the chain
SEED="${SEED:-0x7a3c91d5}" python3 gen.py flag.txt params.h
# --no-mov-flow: the dispatcher uses real jmps instead of the SIGILL/SIGSEGV
# trick. All computation is still mov-only, but valgrind (VEX) can only run the
# binary in this mode - with the default mov-flow it hits "unhandled instruction
# bytes" and runs garbage. Set MOVFLOW=1 for the nastier, valgrind-proof build.
if [ "${MOVFLOW:-0}" = 1 ]; then FLOWFLAG=""; else FLOWFLAG="-Wf--no-mov-flow"; fi
"$MOVCC" chall.c -o chall.unstripped -Wf--q $FLOWFLAG
strip -s -o chall chall.unstripped
rm -f chall.unstripped
mkdir -p ../challenge
cp chall ../challenge/chall
mkdir -p ../release
# deterministic zip (fixed timestamp), chall at the root with mode 0755
python3 - <<'EOF'
import zipfile
zi = zipfile.ZipInfo("chall", date_time=(2026, 1, 1, 0, 0, 0))
zi.external_attr = 0o100755 << 16
zi.compress_type = zipfile.ZIP_DEFLATED
with zipfile.ZipFile("../release/leftover-sample.zip", "w") as z:
    z.writestr(zi, open("../challenge/chall", "rb").read(), compresslevel=9)
EOF
echo "built: $(ls -l chall)"
