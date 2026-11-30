# Challenge 3 — guest image build

Organizer-side build for the appliance root filesystem and disk image.

The image is hand-assembled rather than built with Yocto/OpenEmbedded.
The requirements it has to meet:

- AArch64 Linux, QEMU `virt`, Cortex-A53-class CPU, software emulation
- BusyBox, Python runtime
- Read-only application root filesystem plus a separate writable data
  partition for state that survives a guest reboot
- The ordinary guest tooling baked in as real binaries: `socat`, `curl`
- Unencrypted, partitioned, inspectable with standard tools

## Layout

```text
Challenge-3/
├── services/
│   ├── devlink/src/devlink.py # host-side serial link controller
│   ├── seriald/              # the native daemon (C)
│   └── appliance/            # the Python gateway and management worker
├── firmware/
│   ├── build.sh              # builds everything, end to end
│   ├── run.sh                # local launcher: appliance + device + link
│   ├── kernel/build.sh       # kernel + initramfs
│   ├── rootfs/
│   │   ├── build.sh          # assembles the root filesystem
│   │   └── overlay/          # files copied over the base rootfs
│   │                         # (etc/, init scripts, the identity file)
│   ├── device/
│   │   ├── build.sh          # simulated serial peer firmware image
│   │   └── overlay/init      # the peer firmware
│   └── disk/build.sh         # partition image
└── build/                    # build products (gitignored)
    ├── firmware/             # kernel, rootfs, images and download caches
    ├── services/seriald/     # native service binaries
    └── runtime/              # local runtime staging
```

The appliance's own services live under `services/appliance/` and are
installed into the rootfs by `firmware/rootfs/build.sh`.

## Why not Yocto

Yocto is the usual answer for this shape of appliance, but it is a very
heavy way to produce the same artifact. A hand-assembled image gives:

- a build that completes in minutes rather than hours
- a root filesystem whose contents are exactly what the challenge needs
- no layer machinery, no `ASSUME_PROVIDED`, no host-tool dependencies
- an image that is easy to audit

The participant-facing properties are properties of the *result*, not of
the build system: an unencrypted partitioned disk image with a readable
ext4 root filesystem, bootable with a documented launcher.

## Build stages

1. **kernel** — fetch a pinned kernel tarball, configure it for AArch64
   `virt` with the features the guest needs, build `Image` and an
   initramfs containing BusyBox and the appliance's init.
2. **rootfs** — build BusyBox and the guest tools for AArch64, install a
   Python runtime, lay down the appliance's files from `overlay/`, and
   install the appliance services from `../services/`.
3. **disk** — build a GPT-partitioned raw image: a small boot partition and
   an ext4 root filesystem, plus a writable data partition.

## Output

`build/firmware/` contains:

| File | Contents |
|------|----------|
| `Image` | the AArch64 kernel |
| `initramfs.cpio.gz` | early userspace: BusyBox and the init |
| `rootfs/` | the unpacked application root filesystem |
| `work/root.ext4` | the application root filesystem image |
| `work/data.ext4` | the writable data partition |
| `appliance.img` | the full partitioned disk image |

The `appliance.img` disk image is the participant artifact.
Native service binaries live under `build/services/seriald/`.

All stages honor `BUILD_DIR` (default: `build/` at the challenge root).
`FIRMWARE_OUT` can override the firmware output directory; Make exports it
from `IMAGE_OUT`. Run `make test` for layout and service checks without
downloading or compiling the guest image.
