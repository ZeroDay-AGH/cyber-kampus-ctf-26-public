#!/usr/bin/env bash
# Boot the SIE-1100 appliance stack: the appliance under QEMU, its
# simulated serial peer, and the serial link controller.
#
# The flag is NOT in the appliance image. It is packed at start into a
# tiny ext2 activation partition (vdb) that the guest installs at boot as
# the root-only /root/flag.txt. There is exactly one flag.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)

APPLIANCE_IMAGE=${APPLIANCE_IMAGE:-$HERE/appliance.img}
DEVICE_INITRD=${DEVICE_INITRD:-$HERE/device-initramfs.cpio.gz}
HOSTFWD=${HOSTFWD:-tcp::8080-:8080}
# The interactive port the participant connects INTO. Hosted instances cannot
# dial the player back, so the exploit uses a bind shell on this port instead
# of a reverse shell; QEMU forwards it to the guest below.
SHELL_PORT=${SHELL_PORT:-4444}
DEVLINK_PORT=${DEVLINK_PORT:-4712}
RUNDIR=${RUNDIR:-/tmp/sie1100}
LOGDIR=${LOGDIR:-/tmp/sie1100-logs}

# The address the appliance uses to reach the participant. QEMU's
# user-mode network gives the guest 10.0.2.2 as "the host", but that is
# THIS container, not the machine the participant is on. The container
# therefore works out an address the guest can dial to reach the host
# and hands it to the guest in the activation partition.
#
# HOST_ADDR may be set to override the detection.
HOST_ADDR=${HOST_ADDR:-}
if [ -z "$HOST_ADDR" ]; then
    if [ -e /.dockerenv ]; then
        # Inside a container the default route is the Docker bridge, and
        # the bridge's gateway address is on the host. The guest can
        # reach it, because slirp forwards anything the container can
        # route.
        #
        # Read /proc/net/route rather than shelling out to "ip": that
        # needs iproute2, and a missing tool here would abort the whole
        # container with a bare "command not found" (exit 127) and no
        # useful message. Format: Iface Destination Gateway ...
        # The default route has Destination 00000000, and the gateway is
        # stored as little-endian hex, so decode it to a dotted quad.
        hexgw=$(awk '$2 == "00000000" && $3 != "00000000" { print $3; exit }' \
            /proc/net/route 2>/dev/null || true)
        if [ -n "$hexgw" ]; then
            HOST_ADDR=$(printf '%d.%d.%d.%d' \
                "0x${hexgw:6:2}" "0x${hexgw:4:2}" \
                "0x${hexgw:2:2}" "0x${hexgw:0:2}")
        else
            # Fall back to iproute2 if it is available (prints a dotted quad
            # directly, so it must NOT go through the hex decode above).
            HOST_ADDR=$(ip -4 route show default 2>/dev/null \
                | awk '{print $3; exit}' || true)
        fi
        if [ -z "$HOST_ADDR" ]; then
            # An isolated ("internal") Docker network -- which is how a
            # hosted instance runs -- has no default route at all. The
            # appliance never has to dial the host in that setup (the solve
            # uses a bind shell, not a call-back), so rather than aborting,
            # fall back to the gateway of our own /24. hostname -i yields the
            # container's primary address; the .1 of that subnet is the
            # network's gateway.
            myip=$(hostname -i 2>/dev/null | awk '{print $1; exit}' || true)
            case "$myip" in
                *.*.*.*) HOST_ADDR=$(printf '%s' "$myip" \
                    | awk -F. '{printf "%s.%s.%s.1", $1, $2, $3}') ;;
            esac
        fi
    else
        # Not containerised: QEMU's user-mode gateway is this machine.
        HOST_ADDR=10.0.2.2
    fi
fi
if [ -z "$HOST_ADDR" ]; then
    echo "entrypoint: cannot work out the host address; set HOST_ADDR" >&2
    exit 1
fi
echo "entrypoint: the appliance will dial $HOST_ADDR to reach the host"

# The flag is baked into the container image as a static zeroday{...} value
# (/flag.txt, the one scored flag). Read it when the environment does not
# already set one; the platform never injects the flag through the
# environment, and a local `CTF_FLAG=... docker compose up` still wins for
# development.
if [[ -z "${CTF_FLAG:-}" && -r /flag.txt ]]; then
    CTF_FLAG=$(cat /flag.txt); export CTF_FLAG
fi

root_flag_text=${CTF_FLAG:-${FLAG:-}}
[[ -n "$root_flag_text" ]] || { echo "entrypoint: CTF_FLAG is required" >&2; exit 1; }

[[ -f "$APPLIANCE_IMAGE" ]] || { echo "entrypoint: missing appliance image: $APPLIANCE_IMAGE" >&2; exit 1; }
[[ -f "$DEVICE_INITRD" ]] || { echo "entrypoint: missing device initramfs: $DEVICE_INITRD" >&2; exit 1; }
for tool in qemu-system-aarch64 mke2fs debugfs python3 dd mkdir rm printf sleep kill; do
    command -v "$tool" >/dev/null || {
        echo "entrypoint: missing required tool: $tool" >&2
        exit 1
    }
done

mkdir -p "$RUNDIR" "$LOGDIR"
rm -f "$RUNDIR/prod.sock" "$RUNDIR/device.sock"

# The sealed activation partition. The flag must be a single
# whitespace-free token; the appliance's cmdline and config format assume that anyway.
FLAGS_IMG="$RUNDIR/flags.ext2"
rm -f "$FLAGS_IMG"
printf '%s\n' "$root_flag_text" > "$RUNDIR/root.txt"
printf '%s\n' "$HOST_ADDR" > "$RUNDIR/host_addr.txt"
dd if=/dev/zero of="$FLAGS_IMG" bs=1M count=2 status=none
mke2fs -q -F -t ext2 -L activation "$FLAGS_IMG"
debugfs -w -R "write $RUNDIR/root.txt root.txt" "$FLAGS_IMG" >/dev/null 2>&1
debugfs -w -R "write $RUNDIR/host_addr.txt host_addr.txt" "$FLAGS_IMG" >/dev/null 2>&1

# Direct kernel boot: the kernel and initramfs are read out of the
# appliance image's boot partition (QEMU cannot read a partition out of
# a raw image directly, so it is extracted first).
BOOT="$RUNDIR/boot-partition.img"
dd if="$APPLIANCE_IMAGE" of="$BOOT" bs=1M skip=1 count=96 status=none
debugfs -R "dump -p /Image $RUNDIR/Image" "$BOOT" >/dev/null 2>&1 || true
debugfs -R "dump -p /initramfs.cpio.gz $RUNDIR/initramfs.cpio.gz" "$BOOT" >/dev/null 2>&1 || true
KERNEL="$RUNDIR/Image"
INITRD="$RUNDIR/initramfs.cpio.gz"

# --------------------------------------------------------------------------
# Lab infrastructure: link controller + simulated serial device
# --------------------------------------------------------------------------

echo "entrypoint: starting the link controller"
python3 "$HERE/devlink.py" \
    --prod "$RUNDIR/prod.sock" \
    --listen "$RUNDIR/device.sock" \
    --control "127.0.0.1:$DEVLINK_PORT" \
    >>"$LOGDIR/devlink.log" 2>&1 &
DEVLINK_PID=$!

n=0
until [ -S "$RUNDIR/device.sock" ]; do
    n=$((n + 1))
    [ "$n" -gt 40 ] && { echo "entrypoint: link controller did not start" >&2; exit 1; }
    sleep 0.25
done

echo "entrypoint: starting the simulated serial device"
qemu-system-aarch64 \
    -machine virt -cpu cortex-a53 -m 64 \
    -nographic -monitor none -no-reboot \
    -kernel "$KERNEL" \
    -initrd "$DEVICE_INITRD" \
    -append "console=ttyAMA0 panic=1" \
    -chardev "socket,id=ser,server=off,path=$RUNDIR/device.sock" \
    -serial chardev:ser \
    -net none \
    >>"$LOGDIR/device.log" 2>&1 &
DEVICE_PID=$!

cleanup() {
    kill "$DEVICE_PID" "$DEVLINK_PID" 2>/dev/null || true
    wait "$DEVICE_PID" "$DEVLINK_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# --------------------------------------------------------------------------
# The appliance
# --------------------------------------------------------------------------

echo "entrypoint: booting the appliance (web interface forwarded per HOSTFWD=$HOSTFWD)"
exec qemu-system-aarch64 \
    -machine virt \
    -cpu cortex-a53 \
    -m 512 \
    -nographic \
    -monitor none \
    -no-reboot \
    -kernel "$KERNEL" \
    -initrd "$INITRD" \
    -append "console=ttyAMA0 root=/dev/vda2 ro panic=1" \
    -drive "file=$APPLIANCE_IMAGE,if=virtio,format=raw,cache=unsafe" \
    -drive "file=$FLAGS_IMG,if=virtio,format=raw,readonly=on" \
    -serial "file:$LOGDIR/console.log" \
    -chardev "socket,id=prod,server=on,wait=off,path=$RUNDIR/prod.sock" \
    -device "pci-serial,chardev=prod" \
    -netdev "user,id=mgmt,hostfwd=$HOSTFWD,hostfwd=tcp::${SHELL_PORT}-:${SHELL_PORT}" \
    -device "e1000,netdev=mgmt"
