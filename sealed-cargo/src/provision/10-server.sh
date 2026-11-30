#!/bin/sh
# Stage 1 (runs in the VM as root): the legitimate storage-bay server.
set -eux
B=/dev/shm/build

echo skeld-storage > /etc/hostname
hostname skeld-storage
echo '127.0.1.1 skeld-storage' >> /etc/hosts
ln -sf /usr/share/zoneinfo/UTC /etc/localtime

apk add --no-cache podman iptables      # netavark needs iptables for -p port publishing
rc-update add cgroups default
rc-service cgroups start
rc-update add podman default      # restarts --restart=always containers at boot
rc-update add crond default
rc-service crond start

# Must be the native overlay driver: the challenge is about overlay/<id>/diff on disk.
podman info --format '{{.Store.GraphDriverName}}' | grep -qx overlay
podman info | grep -q 'Native Overlay Diff: "true"'

mkdir -p /srv/cargo-manifest
cp "$B/legit/Containerfile" /srv/cargo-manifest/Containerfile
chmod 644 /srv/cargo-manifest/Containerfile
podman build --network host -t localhost/cargo-manifest:latest /srv/cargo-manifest

podman volume create cargo-data
podman run -d --name cargo-manifest --restart=always \
    -v cargo-data:/cargo:ro -p 8080:8080 localhost/cargo-manifest:latest
podman ps
