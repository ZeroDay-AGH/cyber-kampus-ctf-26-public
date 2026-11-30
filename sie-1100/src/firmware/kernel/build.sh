#!/bin/bash
# Build the AArch64 kernel and the initramfs for the Challenge-3 appliance.
#
# Produces:
#   build/firmware/Image              the AArch64 kernel image
#   build/firmware/initramfs.cpio.gz  early userspace: BusyBox and the appliance init
#
# The kernel is deliberately small: virtio, ext4, 8250 serial on the
# emulated UART, and nothing else. The appliance's real filesystem is the
# ext4 root on the disk image; the initramfs only needs to find it.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/../paths.sh"
OUT="$FIRMWARE_OUT"
WORK="$OUT/work"

KERNEL_VER=6.6
KERNEL_URL="https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-${KERNEL_VER}.tar.xz"

CROSS=${CROSS:-aarch64-linux-gnu-}

JOBS=${JOBS:-12}

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

fetch() {
    local url="$1" dest="$2"
    if [ ! -s "$dest" ]; then
        log "fetching $(basename "$dest")"
        curl -fsSL -o "$dest.part" "$url" || die "download failed: $url"
        mv "$dest.part" "$dest"
    fi
}

# ---------------------------------------------------------------------------
# Kernel
# ---------------------------------------------------------------------------
build_kernel() {
    fetch "$KERNEL_URL" "$WORK/linux-${KERNEL_VER}.tar.xz"

    if [ ! -d "$WORK/linux-${KERNEL_VER}" ]; then
        log "extracting kernel"
        mkdir -p "$WORK/linux-${KERNEL_VER}"
        tar -xJf "$WORK/linux-${KERNEL_VER}.tar.xz" -C "$WORK/linux-${KERNEL_VER}" --strip-components=1
    fi

    # The kernel is rebuilt when the image is missing, or when this
    # build script is newer than the kernel it produced. Without the
    # second condition a configuration change in this file is silently
    # ignored: the kernel stays as it was, and a feature that was
    # enabled here never reaches the running image.
    local rebuild=0
    if [ ! -f "$OUT/Image" ]; then
        rebuild=1
    elif [ "$HERE/build.sh" -nt "$OUT/Image" ]; then
        log "build script changed since the last kernel build"
        rebuild=1
    fi

    if [ "$rebuild" = "1" ]; then
        log "configuring kernel"
        ( cd "$WORK/linux-${KERNEL_VER}"
          make ARCH=arm64 CROSS_COMPILE="${CROSS}" defconfig >/dev/null

          # Apply the challenge's kernel configuration. Start from defconfig
          # and turn off what the appliance does not need.
          #
          # SECURITY_FILE_CAPABILITIES is not in the arm64 defconfig, but
          # the image needs it: the packet capture helper carries file
          # capabilities (cap_net_raw, cap_net_admin) rather than a
          # setuid bit. Without this option the kernel ignores the
          # security.capability xattr and the capture cannot open a raw
          # socket as the unprivileged management account.
          ./scripts/config --disable DEBUG_INFO \
                            --disable MODULE_SIG \
                            --disable SECURITY_SELINUX \
                            --disable NETFILTER_XT_MATCH \
                            --disable IPV6 \
                            --disable BT \
                            --disable WLAN \
                            --enable PARTITION_ADVANCED \
                            --enable EFI_PARTITION \
                            --enable MSDOS_PARTITION \
                            --enable EXT4_FS \
                            --enable EXT4_USE_FOR_EXT2 \
                            --enable SECURITY_FILE_CAPABILITIES \
                            --enable VIRTIO \
                            --enable VIRTIO_PCI \
                            --enable VIRTIO_BLK \
                            --enable VIRTIO_NET \
                            --enable VIRTIO_CONSOLE \
                            --enable SERIAL_AMBA_PL011 \
                            --enable SERIAL_AMBA_PL011_CONSOLE \
                            --enable SERIAL_8250 \
                            --enable SERIAL_8250_PCI \
                            --enable DEVTMPFS \
                            --enable DEVTMPFS_MOUNT \
                            --enable TMPFS \
                            --enable PROC_FS \
                            --enable SYSFS \
                            --enable BLK_DEV_LOOP \
                            --enable BLK_DEV_RAM \
                            --disable DRM \
                            --disable FB \
                            --disable SOUND \
                            --disable WLAN \
                            --disable USB_SUPPORT \
                            --disable INET_DIAG \
                            --disable NETFILTER_XTABLES \
                            --enable EXPERT \
                            --disable IO_URING \
                            --disable USER_NS \
                            --disable BPF_SYSCALL

          # Note: the vendor BSP also turns off userspace address
          # randomization for deterministic field diagnostics. That is a
          # runtime setting (randomize_va_space), applied by the
          # appliance init; it is not a kernel build option here.

          make ARCH=arm64 CROSS_COMPILE="${CROSS}" olddefconfig

          log "building kernel"
          make ARCH=arm64 CROSS_COMPILE="${CROSS}" -j"$JOBS" Image
        )
        cp "$WORK/linux-${KERNEL_VER}/arch/arm64/boot/Image" "$OUT/Image"
    fi
    log "kernel: $OUT/Image"
}

# ---------------------------------------------------------------------------
# Initramfs
# ---------------------------------------------------------------------------
#
# The initramfs contains just enough to mount the root filesystem on the
# disk image and switch to it. It uses the BusyBox built by the rootfs
# stage, so the rootfs stage must run first.
build_initramfs() {
    local IR="$OUT/initramfs"
    local BUSYBOX="$WORK/busybox/busybox"

    [ -x "$BUSYBOX" ] || die "busybox not built yet - run rootfs/build.sh first"

    log "building initramfs"
    rm -rf "$IR"
    mkdir -p "$IR"/{bin,sbin,proc,sys,dev}

    install -m 0755 "$BUSYBOX" "$IR/bin/busybox"

    # BusyBox is built with CONFIG_FEATURE_SH_NOFORK, so the shell runs
    # builtins such as "[" and "echo" as separate processes through
    # execve("/bin/["). Those applet symlinks have to exist, or the shell
    # reports "not found" for its own builtins.
    for applet in sh ash echo test '[' true false mkdir mount umount sleep \
                  ls cat switch_root mdev modprobe; do
        ln -sf busybox "$IR/bin/$applet"
    done

    # The init script: mount the filesystems, find the root, switch.
    cat > "$IR/init" <<'INIT'
#!/bin/busybox sh
# Early userspace for the Challenge-3 appliance.
#
# Mounts the pseudo filesystems, finds the appliance's root filesystem on
# the disk image, and switches to it.

/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t sysfs sysfs /sys
/bin/busybox mount -t devtmpfs devtmpfs /dev
/bin/busybox mkdir -p /dev/pts
/bin/busybox mount -t devpts devpts /dev/pts
/bin/busybox mkdir -p /tmp
/bin/busybox mount -t tmpfs tmpfs /tmp

# Wait for the disks to appear.
/bin/busybox sleep 1

# Local debug mode: boot the appliance image with "appliance-shell" on
# the kernel command line to get an early root shell without starting
# the appliance services.
if grep -q appliance-shell /proc/cmdline; then
    exec /bin/busybox sh
fi

# The root filesystem is partition 2 of the first virtio disk. It is the
# read-only application image; writable state lives on the data partition
# and is mounted by the appliance init.
/bin/busybox mkdir -p /mnt/root
if [ -b /dev/vda2 ]; then
    /bin/busybox mount -t ext4 -o ro /dev/vda2 /mnt/root
elif [ -b /dev/vda1 ]; then
    /bin/busybox mount -t ext4 -o ro /dev/vda1 /mnt/root
else
    echo "no root partition found" >&2
fi

if [ -f /mnt/root/init ]; then
    exec /bin/busybox switch_root /mnt/root /init
fi

echo "PANIC: no root filesystem found" >&2
/bin/busybox ls -l /mnt/root >&2
exec /bin/busybox sh
INIT
    chmod 0755 "$IR/init"

    # Build the cpio archive.
    ( cd "$IR" && find . | cpio -o -H newc --quiet | gzip -9 ) > "$OUT/initramfs.cpio.gz"

    log "initramfs: $OUT/initramfs.cpio.gz"
}

main() {
    mkdir -p "$OUT" "$WORK"
    build_kernel
    build_initramfs
}

main "$@"
