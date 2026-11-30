#!/usr/bin/env bash
# Builds challenge/skeld-storage.qcow2.xz and release/sealed-cargo.zip.
#
# Runs on Linux (tested in WSL2 Fedora 43) and needs: qemu-system-x86_64, qemu-img,
# xorriso, ssh, ssh-keygen, curl, sha512sum, xz, zip.
#
#   ./build.sh all         full build
#   ./build.sh up          prepare disk + boot the VM and wait for SSH (debugging)
#   ./build.sh provision   run the provisioning stages in the running VM
#   ./build.sh export      convert + compress + copy into ../challenge and ../release
#   ./build.sh ssh [cmd]   shell into the running build VM
#   ./build.sh down        kill the build VM
#
# The work directory must be on a Linux filesystem (not /mnt/c): WORK=~/build/sealed-cargo
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$SRC")"
WORK="${WORK:-$HOME/build/sealed-cargo}"
CACHE="$WORK/cache"

# Alpine "tiny" (tiny-cloud) image, hybrid BIOS/UEFI. Pinned.
BASE_URL="https://dl-cdn.alpinelinux.org/alpine/v3.24/releases/cloud"
BASE_IMG="alpine-3.24.4-x86_64-tiny-r0.qcow2"
BASE_SHA512="2b58f6774f7102c8366b00e00eb1075d7e9d30ff2df25fbce2f88952b33da056a582655332495c09f12a5fb07135ebcdf08b9e03710ddc84b74999f01c514f51"

DISK_SIZE="${DISK_SIZE:-1280M}"
SSH_PORT="${SSH_PORT:-2222}"
NAME="skeld-storage"

KEY="$WORK/id_build"
SSH_OPTS=(-i "$KEY" -p "$SSH_PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
          -o LogLevel=ERROR -o ConnectTimeout=5 -o IdentitiesOnly=yes -o IdentityAgent=none)

vm_ssh() { ssh "${SSH_OPTS[@]}" root@127.0.0.1 "$@"; }

fetch_base() {
    mkdir -p "$CACHE"
    if [ ! -f "$CACHE/$BASE_IMG" ]; then
        curl -fL -o "$CACHE/$BASE_IMG" "$BASE_URL/$BASE_IMG"
    fi
    echo "$BASE_SHA512  $CACHE/$BASE_IMG" | sha512sum -c -
}

up() {
    fetch_base
    down || true
    rm -f "$WORK/disk.qcow2" "$WORK/seed.iso" "$KEY" "$KEY.pub" "$WORK/serial.log"
    rm -rf "$WORK/seed"; mkdir -p "$WORK/seed"

    qemu-img convert -O qcow2 "$CACHE/$BASE_IMG" "$WORK/disk.qcow2"
    qemu-img resize "$WORK/disk.qcow2" "$DISK_SIZE"

    # Throwaway key; the comment must not identify anyone.
    ssh-keygen -q -t ed25519 -N '' -C build -f "$KEY"

    cat > "$WORK/seed/meta-data" <<EOF
instance-id: $NAME
local-hostname: $NAME
EOF
    cat > "$WORK/seed/user-data" <<EOF
#!/bin/sh
mkdir -p /root/.ssh && chmod 700 /root/.ssh
echo '$(cat "$KEY.pub")' > /root/.ssh/authorized_keys
chmod 600 /root/.ssh/authorized_keys
echo "root:\$(head -c 24 /dev/urandom | base64)" | chpasswd
sed -i 's/^#*PermitRootLogin.*/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config
rc-service sshd restart
EOF
    xorriso -as mkisofs -quiet -V cidata -J -r -o "$WORK/seed.iso" "$WORK/seed"

    local accel=(-accel tcg)
    [ -w /dev/kvm ] && accel=(-enable-kvm -cpu host)
    qemu-system-x86_64 "${accel[@]}" -m 2048 -smp 4 \
        -drive "file=$WORK/disk.qcow2,if=virtio,format=qcow2" \
        -drive "file=$WORK/seed.iso,if=virtio,format=raw,readonly=on" \
        -netdev "user,id=n0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" \
        -device virtio-net-pci,netdev=n0 \
        -display none -serial "file:$WORK/serial.log" \
        -daemonize -pidfile "$WORK/qemu.pid"

    echo "waiting for ssh..."
    for _ in $(seq 1 120); do
        if vm_ssh true 2>/dev/null; then echo "vm is up"; return 0; fi
        sleep 3
    done
    echo "VM did not come up; see $WORK/serial.log" >&2
    return 1
}

down() {
    if [ -f "$WORK/qemu.pid" ] && kill -0 "$(cat "$WORK/qemu.pid")" 2>/dev/null; then
        kill "$(cat "$WORK/qemu.pid")"; sleep 1
    fi
    rm -f "$WORK/qemu.pid"
}

wait_poweroff() {
    for _ in $(seq 1 120); do
        if ! kill -0 "$(cat "$WORK/qemu.pid" 2>/dev/null)" 2>/dev/null; then return 0; fi
        sleep 2
    done
    echo "VM did not power off" >&2; return 1
}

provision() {
    local flag; flag="$(tr -d '\r\n' < "$SRC/flag.txt")"

    # Everything is staged on tmpfs inside the VM. The plaintext manifest (with the
    # flag) must never be written to the VM's disk.
    vm_ssh 'mkdir -p /dev/shm/build'
    tar -C "$SRC" -cf - provision legit impostor | vm_ssh 'tar -C /dev/shm/build -xf -'
    sed "s|{{FLAG}}|$flag|" "$SRC/manifest.csv.tmpl" \
        | vm_ssh 'mkdir -p /dev/shm/stage && cat > /dev/shm/stage/manifest.csv'

    # Three separate logins: admin sets the server up, the impostor comes later,
    # then build cleanup.
    vm_ssh 'sh /dev/shm/build/provision/10-server.sh'
    vm_ssh 'sh /dev/shm/build/provision/20-impostor.sh'
    if [ -n "${NO_FINALIZE:-}" ]; then echo "NO_FINALIZE set: VM left running"; return 0; fi
    vm_ssh 'sh /dev/shm/build/provision/90-finalize.sh' || true   # ends with poweroff
    wait_poweroff
}

export_image() {
    mkdir -p "$ROOT/challenge" "$ROOT/release"
    rm -f "$WORK/$NAME.qcow2" "$WORK/$NAME.qcow2.xz"
    # No -c: a plain sparse qcow2 compresses much better under xz than zlib clusters do.
    qemu-img convert -O qcow2 "$WORK/disk.qcow2" "$WORK/$NAME.qcow2"
    qemu-img info "$WORK/$NAME.qcow2"
    xz -9e -T1 -k "$WORK/$NAME.qcow2"
    cp "$WORK/$NAME.qcow2.xz" "$ROOT/challenge/$NAME.qcow2.xz"
    rm -f "$ROOT/release/sealed-cargo.zip"
    (cd "$ROOT/challenge" && zip -0 -X "$ROOT/release/sealed-cargo.zip" "$NAME.qcow2.xz")
    ls -l "$WORK/$NAME.qcow2" "$ROOT/challenge/$NAME.qcow2.xz" "$ROOT/release/sealed-cargo.zip"
    sha256sum "$WORK/$NAME.qcow2" "$ROOT/challenge/$NAME.qcow2.xz"
}

case "${1:-all}" in
    all)       up; provision; export_image ;;
    up)        up ;;
    provision) provision ;;
    export)    export_image ;;
    ssh)       shift; vm_ssh "$@" ;;
    down)      down ;;
    clean)     down || true; rm -rf "$WORK/disk.qcow2" "$WORK/seed" "$WORK/seed.iso" "$KEY" "$KEY.pub" \
                   "$WORK/serial.log" "$WORK/$NAME.qcow2" "$WORK/$NAME.qcow2.xz" ;;
    *)         echo "usage: $0 {all|up|provision|export|ssh|down|clean}" >&2; exit 2 ;;
esac
