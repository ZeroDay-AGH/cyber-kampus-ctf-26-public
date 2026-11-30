#!/bin/bash
# Build the Challenge-3 appliance disk image.
#
# Produces an unencrypted, partitioned raw disk image:
#
#   build/firmware/appliance.img
#     p1  64 MiB   ext4   boot   (kernel + initramfs, read-only)
#     p2  rest     ext4   root   (the appliance filesystem, writable)
#     p3  32 MiB   ext4   data   (state that survives a guest reboot)
#
# The layout mirrors what a Wic image would produce: the participant can
# mount the partitions read-only and inspect the real files, or just run the
# image. Nothing is encrypted, so standard partition tools are enough to
# extract it.
#
# Requires the rootfs and kernel stages to have run first.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/../paths.sh"
OUT="$FIRMWARE_OUT"
WORK="$OUT/work"
ROOTFS="$OUT/rootfs"
IMAGE="$OUT/appliance.img"

BOOT_SIZE_MB=96
DATA_SIZE_MB=32
ROOT_SIZE_MB=512

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[ -d "$ROOTFS" ] || die "rootfs not built yet - run rootfs/build.sh first"
[ -f "$OUT/Image" ] || die "kernel not built yet - run kernel/build.sh first"
[ -f "$OUT/initramfs.cpio.gz" ] || die "initramfs not built yet - run kernel/build.sh first"

# ---------------------------------------------------------------------------
# Build a filesystem tree for a partition and pack it into an ext4 image
# ---------------------------------------------------------------------------
make_ext4() {
    local name="$1" size_mb="$2" tree="$3" out="$4"

    log "packing $name ($size_mb MiB)"
    rm -f "$out"
    # mkfs.ext4 wants a file of the right size; sparse is fine.
    truncate -s "${size_mb}M" "$out"

    # Populate via a loop mount would need root. Use `mke2fs -d`, which
    # writes the directory tree into the image without mounting it.
    mke2fs -q -t ext4 -F -L "$name" -d "$tree" "$out" "${size_mb}M"
}

# ---------------------------------------------------------------------------
# File capabilities
# ---------------------------------------------------------------------------
#
# The capture helper carries cap_net_raw and cap_net_admin so the
# unprivileged management account can open a raw socket without the
# binary being setuid-root.
#
# A capability is a security.capability extended attribute, and this
# stage has to carry it into the image. It cannot rely on "mke2fs -d"
# copying it, because this stage runs under fakeroot so the image
# carries the intended root ownership - and fakeroot intercepts
# getxattr with a shim that cannot read the security.capability
# namespace. It reports the attribute as absent, and mke2fs fails with
# "No data available".
#
# The rootfs stage therefore sets the capability on the built binary,
# which lives outside the rootfs tree, and this stage writes the
# attribute straight into the packed image with debugfs. debugfs talks
# to the filesystem directly and is not affected by fakeroot.
set_capability_in_image() {
    local image="$1" path="$2" caps="$3"
    local source="$WORK/tcpdump/tcpdump"
    local blob="$WORK/capability.bin"

    [ -f "$source" ] || die "capability source missing: $source"

    # Read the attribute as the real build user, outside the fakeroot
    # preload: this is the same file the rootfs stage set it on.
    if ! env -u LD_PRELOAD python3 - "$source" "$blob" <<'PY'
import os, sys
try:
    value = os.getxattr(sys.argv[1], "security.capability")
except OSError as exc:
    sys.exit("cannot read security.capability: %s" % exc)
with open(sys.argv[2], "wb") as fh:
    fh.write(value)
PY
    then
        die "could not read the capability attribute of $source"
    fi

    # Write it into the image. "ea_set -f" takes the value from a file,
    # which is the only way to set a binary attribute - the value form
    # of the command stores text.
    printf 'ea_set -f %s %s security.capability\n' "$blob" "$path" \
        | debugfs -w "$image" >/dev/null 2>&1 \
        || die "could not set the capability attribute in $image"

    log "capability $caps set on $path in $(basename "$image")"
}

# ---------------------------------------------------------------------------
# Assemble
# ---------------------------------------------------------------------------
build_image() {
    local boot_tree="$WORK/tree-boot"
    local data_tree="$WORK/tree-data"

    log "assembling boot partition"
    rm -rf "$boot_tree"
    mkdir -p "$boot_tree"/{boot,}
    install -m 0644 "$OUT/Image" "$boot_tree/boot/Image"
    install -m 0644 "$OUT/initramfs.cpio.gz" "$boot_tree/boot/initramfs.cpio.gz"
    # The QEMU firmware loader reads the kernel and initrd from here.
    cp "$boot_tree/boot/Image" "$boot_tree/Image"
    cp "$boot_tree/boot/initramfs.cpio.gz" "$boot_tree/initramfs.cpio.gz"

    log "assembling data partition"
    rm -rf "$data_tree"
    mkdir -p "$data_tree"
    # The serial daemon's configuration directory. Owned by the appliance
    # group so the management worker (running as mgmt, member of the
    # group) can write the configuration file.
    install -d -o 0 -g 1002 -m 0770 "$data_tree/seriald"

    local root_mb=$ROOT_SIZE_MB

    make_ext4 boot "$BOOT_SIZE_MB" "$boot_tree" "$WORK/boot.ext4"
    make_ext4 root "$root_mb"        "$ROOTFS" "$WORK/root.ext4"
    make_ext4 data "$DATA_SIZE_MB"   "$data_tree" "$WORK/data.ext4"

    # The capture helper's capability has to be carried into the root
    # partition by hand; see set_capability_in_image for why.
    set_capability_in_image "$WORK/root.ext4" "/usr/sbin/tcpdump" \
        "cap_net_raw,cap_net_admin"

    # Partition table: three partitions, sized to match the ext4 images.
    # sfdisk is used rather than sgdisk because it is part of util-linux,
    # which is always present.
    local boot_sectors=$((BOOT_SIZE_MB * 2048))
    local root_sectors=$((ROOT_SIZE_MB * 2048))
    local data_sectors=$((DATA_SIZE_MB * 2048))

    # The image has to be big enough for the partitions *and* the GPT
    # metadata, which lives at both ends of the disk.
    local total_sectors=$((2048 + boot_sectors + root_sectors + data_sectors + 2048))
    local image_mb=$(( (total_sectors + 2047) / 2048 ))

    log "writing $IMAGE (${image_mb} MiB)"
    rm -f "$IMAGE"
    truncate -s "${image_mb}M" "$IMAGE"

    printf 'label: gpt\n' > "$WORK/parttable.txt"
    printf '1 : start=%d, size=%d, type=linux\n' $((2048)) "$boot_sectors" >> "$WORK/parttable.txt"
    printf '2 : start=%d, size=%d, type=linux\n' $((2048 + boot_sectors)) "$root_sectors" >> "$WORK/parttable.txt"
    printf '3 : start=%d, size=%d, type=linux\n' $((2048 + boot_sectors + root_sectors)) "$data_sectors" >> "$WORK/parttable.txt"

    # The partition contents are written first and the table afterwards.
    # The last partition reaches the end of the disk, where GPT keeps its
    # backup header, so writing the ext4 images over an existing table
    # would destroy it.
    #
    # Keep offsets in sectors for the partition table; convert them to
    # MiB blocks for dd because every partition start is MiB-aligned.
    local part
    local -a starts=($((2048)) $((2048 + boot_sectors)) $((2048 + boot_sectors + root_sectors)))
    local i=0
    for part in boot root data; do
          dd if="$WORK/${part}.ext4" of="$IMAGE" bs=1M \
              seek="$((starts[$i] / 2048))" \
           conv=notrunc status=none
        i=$((i + 1))
    done

    sfdisk --quiet --no-reread "$IMAGE" < "$WORK/parttable.txt"

    log "partition table:"
    sfdisk --list "$IMAGE"

    log "image: $IMAGE ($(stat -c%s "$IMAGE") bytes)"
}

build_image
