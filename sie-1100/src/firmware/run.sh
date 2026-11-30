#!/bin/bash
# Boot the Challenge-3 appliance image in QEMU with its simulated serial
# peer.
#
# Usage:
#   ./run.sh                  boot with the console logged to build/firmware/console.log
#   ./run.sh --console        boot with the console on the terminal
#   ./run.sh --debug          boot with GDB on :1234, console on the terminal
#   ./run.sh --shell          early root shell in the initramfs (local work)
#   ./run.sh --snapshot       write changes to a private overlay, not the image
#   ./run.sh --hostfwd SPEC   host forwarding for the management port
#                             (default tcp::8080-:8080)
#   ./run.sh --flag-root FILE attach the deployment flag, readable by root
#                             (baked into a sealed activation partition)
#
# Two QEMU processes and one link controller run together:
#   qemu1 : the converter appliance (this image)
#           eth0    the management interface, reachable by the participant
#           ttyS0   the product serial port, a pci-serial UART
#   qemu2 : the simulated serial device (telemetry towards the converter)
#   devlink.py : bridges the two serial ports; carries the appliance's
#           port up/down commands and enforces detachment
#
# The device has no network interface and no management surface.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
source "$HERE/paths.sh"
OUT="$FIRMWARE_OUT"
IMAGE="$OUT/appliance.img"

DEBUG=0
SHELL_DEBUG=0
SNAPSHOT=0
CONSOLE=0
HOSTFWD="tcp::8080-:8080"
# Optional deployment flags (one file each), packed at launch into a
# tiny ext2 image attached as the sealed activation partition (vdb).
# The hosted runtime sets these per instance; local runs keep the
# factory placeholders baked into the image.
FLAG_ROOT=""
# The link controller's control port, which the appliance reports the
# serial port state to.
DEVLINK_PORT=4712
KERNEL=""
INITRD=""

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --debug)    DEBUG=1; shift ;;
        --shell)    SHELL_DEBUG=1; shift ;;
        --console)  CONSOLE=1; shift ;;
        --snapshot) SNAPSHOT=1; shift ;;
        --hostfwd)  HOSTFWD="$2"; shift 2 ;;
        --flag-root) FLAG_ROOT="$2"; shift 2 ;;
        --kernel)   KERNEL="$2"; shift 2 ;;
        --initrd)   INITRD="$2"; shift 2 ;;
        *) echo "unknown option: $1" >&2; exit 2 ;;
    esac
done

[ -f "$IMAGE" ] || die "image not built yet - run firmware/build.sh first"

# A private overlay keeps the pristine image untouched and makes "reset"
# a matter of deleting one file.
DISK="$IMAGE"
if [ "$SNAPSHOT" = "1" ]; then
    DISK="$OUT/appliance-overlay.img"
    rm -f "$DISK"
    cp "$IMAGE" "$DISK"
    log "using a private overlay: $DISK"
fi

# Runtime sockets for the serial link.
RUNDIR="$OUT/run"
mkdir -p "$RUNDIR"
rm -f "$RUNDIR/prod.sock" "$RUNDIR/device.sock"

# Direct kernel boot: the kernel and initramfs are read out of the boot
# partition of the image by QEMU's virtio-blk device, so the image is the
# only artefact the participant needs.
# QEMU cannot read a partition out of a raw image directly, so the boot
# partition is extracted into the kernel/initrd pair.
if [ -z "$KERNEL" ] || [ -z "$INITRD" ]; then
    BOOT="$OUT/boot-partition.img"
    log "extracting the boot partition"
    # The first partition starts at LBA 2048, which is 1 MiB into the
    # image. The GPT occupies the first megabyte.
    dd if="$IMAGE" of="$BOOT" bs=1M skip=1 count=96 status=none
    # pull the kernel and initrd out of the partition with debugfs
    debugfs -R "dump -p /Image $OUT/Image" "$BOOT" >/dev/null 2>&1 || true
    debugfs -R "dump -p /initramfs.cpio.gz $OUT/initramfs.cpio.gz" "$BOOT" >/dev/null 2>&1 || true
    KERNEL="$OUT/Image"
    INITRD="$OUT/initramfs.cpio.gz"
fi

# ---------------------------------------------------------------------------
# Lab infrastructure: link controller + device firmware
# ---------------------------------------------------------------------------

log "starting the link controller"
python3 "$ROOT/services/devlink/src/devlink.py" \
    --prod "$RUNDIR/prod.sock" \
    --listen "$RUNDIR/device.sock" \
    --control "127.0.0.1:$DEVLINK_PORT" \
    --wire-log "$OUT/wire.log" \
    >>"$OUT/devlink.log" 2>&1 &
DEVLINK_PID=$!

# The device QEMU is a socket client of the link controller; give the
# controller a moment to create its listening socket first.
n=0
until [ -S "$RUNDIR/device.sock" ]; do
    n=$((n + 1))
    [ "$n" -gt 40 ] && die "link controller did not start"
    sleep 0.25
done

log "starting the simulated serial device"
DEVICE_INITRD="$OUT/device-initramfs.cpio.gz"
qemu-system-aarch64 \
    -machine virt -cpu cortex-a53 -m 64 \
    -nographic -monitor none -no-reboot \
    -kernel "$KERNEL" \
    -initrd "$DEVICE_INITRD" \
    -append "console=ttyAMA0 panic=1" \
    -chardev "socket,id=ser,server=off,path=$RUNDIR/device.sock" \
    -serial chardev:ser \
    -net none \
    >>"$OUT/device.log" 2>&1 &
DEVICE_PID=$!

cleanup() {
    kill "$DEVICE_PID" "$DEVLINK_PID" 2>/dev/null || true
    wait "$DEVICE_PID" "$DEVLINK_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# ---------------------------------------------------------------------------
# The appliance
# ---------------------------------------------------------------------------

SERIAL_LOG="$OUT/console.log"
APPEND="console=ttyAMA0 root=/dev/vda2 ro panic=1"
CONSOLE_ARG="-serial file:$SERIAL_LOG"
if [ "$SHELL_DEBUG" = "1" ]; then
    APPEND="$APPEND appliance-shell"
    CONSOLE_ARG="-serial stdio"
    log "early root shell: the appliance rootfs is NOT started in this mode"
fi
if [ "$DEBUG" = "1" ]; then
    CONSOLE_ARG="-serial stdio"
fi
if [ "$CONSOLE" = "1" ]; then
    CONSOLE_ARG="-serial stdio"
fi

# The management interface is on QEMU's user-mode network. The guest
# dials the host through 10.0.2.2 on any port, which is what the reverse
# shells in the challenge rely on; the host reaches the web interface
# through the hostfwd rule.
NETDEV_ARG="user,id=mgmt"
if [ -n "$HOSTFWD" ]; then
    NETDEV_ARG="$NETDEV_ARG,hostfwd=$HOSTFWD"
fi

QEMU_ARGS=(
    -machine virt
    -cpu cortex-a53
    -m 512
    -nographic
    -monitor none
    -no-reboot
    -kernel "$KERNEL"
    -initrd "$INITRD"
    -append "$APPEND"
    -drive "file=$DISK,if=virtio,format=raw,cache=unsafe"
    $CONSOLE_ARG
    # Product serial port: a pci-serial UART, separate from the console.
    -chardev "socket,id=prod,server=on,wait=off,path=$RUNDIR/prod.sock"
    -device "pci-serial,chardev=prod"
    -netdev "$NETDEV_ARG"
    # The management interface. The vendor BSP used the PRO/1000 that
    # every board of that generation shipped with; it is the nicest
    # driver in the kernel and has no virtio quirks.
    -device "e1000,netdev=mgmt"
)

if [ "$DEBUG" = "1" ]; then
    QEMU_ARGS+=(-S -gdb tcp::1234)
    log "GDB on :1234"
fi

if [ -n "$FLAG_ROOT" ]; then
    [ -f "$FLAG_ROOT" ] || die "root flag file not found: $FLAG_ROOT"
    FLAGS_IMG="$OUT/flags.ext2"
    rm -f "$FLAGS_IMG"
    dd if=/dev/zero of="$FLAGS_IMG" bs=1M count=2 status=none
    mke2fs -q -F -t ext2 -L activation "$FLAGS_IMG"
    [ -n "$FLAG_ROOT" ] && debugfs -w -R "write $FLAG_ROOT root.txt" \
        "$FLAGS_IMG" >/dev/null 2>&1
    QEMU_ARGS+=(-drive "file=$FLAGS_IMG,if=virtio,format=raw,readonly=on")
    log "attaching the activation partition with deployment flags"
fi

log "booting the appliance (console log: $SERIAL_LOG)"
exec qemu-system-aarch64 "${QEMU_ARGS[@]}"
