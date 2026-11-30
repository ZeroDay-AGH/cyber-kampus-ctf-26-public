#!/bin/bash
# Build the simulated serial peer firmware: a tiny initramfs with a
# static busybox and the peer init script. Booted as the second QEMU
# process by run.sh.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/../paths.sh"
OUT="$FIRMWARE_OUT"
WORK="$OUT/work"
BB="$WORK/busybox/busybox"

[ -x "$BB" ] || {
    echo "busybox not built yet - run firmware/rootfs/build.sh first" >&2
    exit 1
}

STAGE="$WORK/tree-device"
rm -rf "$STAGE"
mkdir -p "$STAGE/bin"

cp "$BB" "$STAGE/bin/busybox"
for app in sh awk mount hostname sleep mkdir echo printf cat; do
    ln -s busybox "$STAGE/bin/$app"
done

cp -r "$HERE/overlay/init" "$STAGE/init"
chmod +x "$STAGE/init"

rm -f "$OUT/device-initramfs.cpio.gz"
( cd "$STAGE" && find . -print0 | cpio --null -ov --format=newc 2>/dev/null \
    | gzip -9 > "$OUT/device-initramfs.cpio.gz" )

echo "built: $OUT/device-initramfs.cpio.gz"
