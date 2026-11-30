#!/bin/sh
# Stage 2 (runs in the VM as root): what the impostor did.
#
# The build context and the plaintext manifest live only on tmpfs (/dev/shm), so
# neither the Containerfile nor the flag is ever written to the VM's disk.
set -eux
B=/dev/shm/build
CTX=/dev/shm/.o2
STAGE=/dev/shm/stage
IMG=localhost/o2-filter-maint:latest

mkdir -p "$CTX"
cp "$B/impostor/Containerfile" "$B/impostor/keygen.sh" "$B/impostor/seal.sh" "$CTX/"
chmod 644 "$CTX/Containerfile"
chmod 755 "$CTX/keygen.sh" "$CTX/seal.sh"

# One layer per instruction (the default). Never --squash: the challenge needs the
# keygen layer and the rm layer to be separate.
podman build --network host -t "$IMG" "$CTX"

# Seal the manifest. Same command as the cron job, but against the tmpfs stage.
test -s "$STAGE/manifest.csv"
podman run --rm --network none --name o2-filter-maint -v "$STAGE:/cargo" "$IMG"
test ! -e "$STAGE/manifest.csv"
test -s "$STAGE/manifest.csv.sealed"

VOL="$(podman volume inspect cargo-data --format '{{.Mountpoint}}')"
cp "$STAGE/manifest.csv.sealed" "$STAGE/READ_ME.txt" "$VOL/"
chmod 644 "$VOL/manifest.csv.sealed" "$VOL/READ_ME.txt"
rm -rf "$STAGE" "$CTX"

# Persistence: keep sealing whatever the crew puts in the bay.
cat >> /etc/crontabs/root <<'EOF'
*/10	*	*	*	*	/usr/bin/podman run --rm --network none --name o2-filter-maint -v cargo-data:/cargo localhost/o2-filter-maint:latest >/dev/null 2>&1
EOF

# Anti-forensics.
ln -sf /dev/null /root/.ash_history

# --- sanity checks: is the trick really on disk? ---------------------------------
S=/var/lib/containers/storage
podman history --no-trunc "$IMG"
podman history --no-trunc "$IMG" | grep -q 'keygen.sh'
podman history --no-trunc "$IMG" | grep -q 'rm -f /opt/o2/priv.der'

# exactly one real priv.der (lower layer) and one whiteout (char device 0:0) above it
n_file="$(find "$S/overlay" -path '*/diff/opt/o2/priv.der' -type f | wc -l)"
n_wh="$(find "$S/overlay" -path '*/diff/opt/o2/priv.der' -type c | wc -l)"
find "$S/overlay" -path '*/diff/opt/o2/*' -exec ls -l {} +
[ "$n_file" = 1 ] && [ "$n_wh" = 1 ]

# the final image must not contain the key
if podman run --rm --network none --entrypoint ls "$IMG" /opt/o2 | grep -q -e priv.der -e keygen.sh; then
    echo "priv.der/keygen.sh visible in final image" >&2; exit 1
fi
echo "impostor stage OK"
