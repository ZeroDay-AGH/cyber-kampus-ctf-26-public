#!/bin/sh
# Start the inner dockerd (unix socket only, shared with jobguard through a volume),
# then make sure the job image and the isolated job network exist.
set -eu

# Disk cap: the inner Docker lives on its own fixed-size XFS image, so jobs can never
# use more than DIND_DISK_SIZE of the host disk. Recreated on every start (all state
# here is disposable: the job image is re-imported and the network re-created below).
# prjquota makes "overlay2.size" (per-container rootfs limit, daemon.json) work.
DISK_DIR=/var/lib/skeld-disk
DISK_IMG="$DISK_DIR/docker.img"
mkdir -p "$DISK_DIR" /var/lib/docker
if mountpoint -q /var/lib/docker; then umount /var/lib/docker; fi
rm -f "$DISK_IMG"
truncate -s "${DIND_DISK_SIZE:-10G}" "$DISK_IMG"
mkfs.xfs -q "$DISK_IMG"
mount -t xfs -o loop,prjquota "$DISK_IMG" /var/lib/docker || { echo "[skeld-dind] cannot mount disk image"; exit 1; }
echo "[skeld-dind] docker data on $(df -h /var/lib/docker | awk 'NR==2{print $2" "$1}') (xfs, prjquota)"

mkdir -p /run/dind
# per-job rootfs limit from .env (JOB_DISK)
sed "s/@JOB_DISK@/${JOB_DISK:-1G}/" /etc/docker/daemon.json > /run/daemon.json
dockerd-entrypoint.sh dockerd --host="$DOCKER_HOST" --config-file /run/daemon.json &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null; wait "$pid"' TERM INT

i=0
until docker info >/dev/null 2>&1; do
  i=$((i + 1))
  [ "$i" -lt 60 ] || { echo "dockerd did not start"; exit 1; }
  kill -0 "$pid" 2>/dev/null || { echo "dockerd exited"; exit 1; }
  sleep 1
done

# Re-import the job image every start so it always matches this image's rootfs.
echo "[skeld-dind] importing skeld-job:1"
tar -C /opt/skeld-job-rootfs -c . | docker import \
  --change 'ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin' \
  --change 'CMD ["/bin/sh"]' \
  - skeld-job:1 >/dev/null
docker image prune -f >/dev/null

if ! docker network inspect skeld-jobs >/dev/null 2>&1; then
  echo "[skeld-dind] creating network skeld-jobs"
  docker network create --internal \
    -o com.docker.network.bridge.enable_icc=false \
    -o com.docker.network.bridge.gateway_mode_ipv4=isolated \
    -o com.docker.network.bridge.gateway_mode_ipv6=isolated \
    skeld-jobs >/dev/null
fi

echo "[skeld-dind] ready: $(docker info --format 'runtimes={{range $k, $v := .Runtimes}}{{$k}},{{end}} default={{.DefaultRuntime}}')"
wait "$pid"
