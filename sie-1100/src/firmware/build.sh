#!/bin/bash
# Build the Challenge-3 appliance image end to end.
#
# Stages, in dependency order:
#   services/seriald/build.sh  the root serial daemon
#   firmware/rootfs/build.sh      BusyBox, guest tooling, appliance files
#   firmware/kernel/build.sh      kernel + early-userspace initramfs
#   firmware/device/build.sh      simulated serial peer firmware
#   firmware/disk/build.sh        the partitioned appliance.img
#
# Each stage is incremental: rerunning skips work that is already done, so
# iterating on one stage does not rebuild the world.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/paths.sh"
mkdir -p "$FIRMWARE_OUT"

# Stages that set ownership (rootfs layout, disk packing) run unde
# fakeroot when it is available: the build user does not need to be root
# for the image to carry proper root-owned files.
#
# The rootfs and disk stages must share ONE fakeroot database: fakeroot
# only records chown/chmod metadata for the lifetime of a session, and
# without the saved state the disk stage would pack the real (build-user)
# ownership and the accessibility-masked modes instead of the intended
# ones - /home/mgmt and the placeholder flags would come out root-owned.
FR=""
FR_LOAD=""
FR_STATE="$FIRMWARE_OUT/.fakeroot-state"
if command -v fakeroot >/dev/null 2>&1; then
    rm -f "$FR_STATE"
    FR="fakeroot -s $FR_STATE"
    FR_LOAD="fakeroot -i $FR_STATE -s $FR_STATE"
fi

"$HERE/../services/seriald/build.sh"
$FR "$HERE/rootfs/build.sh"
"$HERE/kernel/build.sh"
"$HERE/device/build.sh"
$FR_LOAD "$HERE/disk/build.sh"

printf '\033[1;34m==>\033[0m done. Boot with firmware/run.sh\n'
