#!/usr/bin/env bash
# Author-side checks on the shipped handout. Run as root on Linux (loop mounts).
#
#   ./verify.sh [extra forbidden strings...]
#
# Pass anything that must not appear in the image (host username, real name, email)
# as arguments; they are deliberately not stored in this repo.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$SRC")"
T="$(mktemp -d "${TMPDIR:-/var/tmp}/sealed-cargo-verify.XXXXXX")"
LOOP=""
cleanup() {
    mountpoint -q "$T/mnt" && umount "$T/mnt"
    [ -n "$LOOP" ] && losetup -d "$LOOP"
    rm -rf "$T"
}
trap cleanup EXIT

echo "== decompress + convert"
xz -dc "$ROOT/challenge/skeld-storage.qcow2.xz" > "$T/img.qcow2"
qemu-img info "$T/img.qcow2" | grep -E 'virtual size|backing|Snapshot' || true
qemu-img convert -O raw "$T/img.qcow2" "$T/img.raw"

echo "== raw image string searches (every count must be 0)"
FLAG="$(tr -d '\r\n' < "$SRC/flag.txt")" python3 - "$T/img.raw" "$@" <<'PY'
import base64, mmap, os, sys
flag = os.environ["FLAG"].encode()
body = flag[len(b"zeroday{"):-1]
needles = {
    "flag prefix": b"zeroday{",
    "flag body": body,
    "flag prefix utf16": "zeroday{".encode("utf-16-le"),
    "flag body utf16": body.decode().encode("utf-16-le"),
    "build key file name": b"id_build.pub",
}
# base64 of the flag at all three alignments (drop the chars that depend on neighbours)
for off in range(3):
    b = base64.b64encode(b"\0" * off + flag)
    needles[f"flag base64 (offset {off})"] = b[4 if off else 0:len(b) - 4]
for extra in sys.argv[2:]:
    needles[f"forbidden '{extra}'"] = extra.encode()
    needles[f"forbidden '{extra}' utf16"] = extra.encode("utf-16-le")
bad = 0
with open(sys.argv[1], "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
    for name, n in needles.items():
        c, pos = 0, m.find(n)
        while pos != -1:
            c += 1
            pos = m.find(n, pos + 1)
        print(f"  {c:4d}  {name}")
        bad += c
sys.exit(1 if bad else 0)
PY

echo "== clean-room solve"
mkdir "$T/mnt"
LOOP="$(losetup -fP --show -r "$T/img.raw")"; sleep 1
mount -o ro,noload "${LOOP}p3" "$T/mnt"
if [ -e "$T/mnt/root/.ssh" ] || [ -e "$T/mnt/var/lib/cloud" ]; then
    echo "build access leftovers present" >&2; exit 1
fi
OUT="$(python3 "$ROOT/writeup/solve.py" "$T/mnt")"
echo "$OUT"
[ "$(echo "$OUT" | tail -1)" = "$(tr -d '\r\n' < "$SRC/flag.txt")" ] && echo "SOLVE OK"

echo "== key is on disk exactly once, as DER only (no carvable PEM copy)"
# Note: the image legitimately contains other PEM keys (SSH host keys, library
# self-test vectors), so this checks for *our* key rather than for PEM headers.
PRIV="$(find "$T/mnt/var/lib/containers/storage/overlay" -path '*/diff/opt/o2/priv.der' -type f)"
[ "$(echo "$PRIV" | wc -l)" = 1 ]
openssl pkey -inform DER -in "$PRIV" -traditional -out "$T/trad.pem"
python3 - "$T/img.raw" "$PRIV" "$T/trad.pem" <<'PY'
import base64, mmap, sys
der = open(sys.argv[2], "rb").read()
pkcs8_line = base64.b64encode(der)[:64]
trad_line = open(sys.argv[3], "rb").read().split(b"\n")[1]
def count(m, n):
    c, pos = 0, m.find(n)
    while pos != -1:
        c, pos = c + 1, m.find(n, pos + 1)
    return c
with open(sys.argv[1], "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
    res = {"DER copies (want 1)": count(m, der), "PKCS8 PEM (want 0)": count(m, pkcs8_line),
           "traditional PEM (want 0)": count(m, trad_line)}
for k, v in res.items():
    print(f"  {v:4d}  {k}")
sys.exit(0 if list(res.values()) == [1, 0, 0] else 1)
PY

echo "== release zip matches challenge/"
unzip -p "$ROOT/release/sealed-cargo.zip" skeld-storage.qcow2.xz | cmp - "$ROOT/challenge/skeld-storage.qcow2.xz" && echo "ZIP OK"
[ "$(unzip -Z1 "$ROOT/release/sealed-cargo.zip" | wc -l)" = 1 ]

echo "== sha256"
sha256sum "$ROOT/challenge/skeld-storage.qcow2.xz" "$T/img.qcow2"
echo "ALL CHECKS PASSED"
