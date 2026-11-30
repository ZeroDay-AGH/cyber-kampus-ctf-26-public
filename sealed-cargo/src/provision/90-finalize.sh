#!/bin/sh
# Stage 3 (runs in the VM as root): remove build access, shrink, power off.
set -ux

# Build access and first-boot provisioning leftovers (user-data holds the build key).
rm -rf /root/.ssh /var/lib/cloud
rc-update del tiny-cloud-boot boot
rc-update del tiny-cloud-early default
rc-update del tiny-cloud-main default
rc-update del tiny-cloud-final default
apk del tiny-cloud tiny-cloud-openrc || true
sed -i '/tiny-cloud/d' /var/log/messages

# Size.
rm -rf /var/cache/apk/* /usr/share/man /usr/share/doc /dev/shm/build /dev/shm/stage /dev/shm/.o2

# Kernel modules are gzip-compressed and are the largest incompressible part of the
# handout. Drop groups this server never loads. Storage, network, USB and input
# drivers stay, so the image still boots on other hypervisors.
KV="$(uname -r)"
M="/lib/modules/$KV/kernel"
for d in fs/xfs fs/btrfs fs/smb fs/ocfs2 fs/nfs fs/nfsd fs/nfs_common fs/lockd fs/f2fs fs/ceph \
         fs/gfs2 fs/ntfs3 fs/dlm fs/nilfs2 fs/jfs \
         drivers/gpu drivers/md drivers/target drivers/message drivers/xen drivers/infiniband \
         net/sunrpc net/ceph net/sctp net/openvswitch sound; do
    rm -rf "${M:?}/$d"
done
depmod -a "$KV"
rm -f /boot/System.map-*

# Zero free space so deleted blocks do not survive and the image compresses.
dd if=/dev/zero of=/zero bs=1M 2>/dev/null
sync
rm -f /zero
sync

poweroff
