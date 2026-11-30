# Challenge-3 runtime container

Runs the SIE-1100 appliance stack — the appliance under
`qemu-system-aarch64`, its simulated serial peer, and the serial link
controller — and exposes the technician web interface on port **8080**.

Boot chain: BusyBox init mounts the read-only rootfs plus the writable
data partition, installs the per-deployment flags from the sealed
activation partition (vdb), then starts `seriald` (root), the
management worker (`mgmt`), and the web gateway (`www`) under their own
accounts.

The flag is **not baked into the appliance image**. At container start it
is packed into a tiny ext2 activation partition (`root.txt`) that the guest
installs at boot as the root-only `/root/flag.txt`. There is one flag.

## Build

From the challenge root. The multi-stage runtime Dockerfile builds the
appliance and simulated-device images before packaging the runtime:

```bash
docker build --file runtime/Dockerfile \
  --build-arg ALLOW_INSECURE_DOWNLOADS=1 \
  --tag sie-1100-appliance:latest .
```

For networks with a trusted certificate chain, omit the build argument or
set it to `0`. Set it to `1` only for local TLS-intercepted build networks.

## Run

`CTF_FLAG` (the flag) overrides the baked `/flag.txt`. It must be a single
whitespace-free token. `FLAG` is accepted as a fallback name.

```bash
docker run --rm -p 8080:8080 \
  -e CTF_FLAG='zeroday{local_flag_for_testing}' \
  sie-1100-appliance:latest
```

The web interface is at `http://127.0.0.1:8080`. For callback-based
interactions, configure the participant's callback host to an address
reachable from the Docker container, such as the host's LAN address.

Compose (same contract):

```bash
CTF_FLAG='zeroday{...}' docker compose up --build
```

If QEMU dies immediately inside Docker on some hosts:

```bash
docker run --rm -p 8080:8080 --security-opt seccomp=unconfined ...
```

Local QEMU without Docker:

```bash
make run            # baked local-testing flag
./firmware/run.sh --flag-root /path/to/root.txt
```

`make runtime-stage` copies local artifacts into `build/runtime/`, never
into this source directory. The Dockerfile builds firmware independently.
`make clean` removes final artifacts and staging while preserving download
and compilation caches; `make clean-all` removes the entire `build/` tree.

## Env

| Variable | Default | Role |
| --- | --- | --- |
| `CTF_FLAG` | baked `/flag.txt` | The flag, installed for root |
| `FLAG` | | Fallback name |
| `HOSTFWD` | `tcp::8080-:8080` | slirp host forwarding for the web interface |
| `APPLIANCE_IMAGE` | `/app/appliance.img` | The appliance disk image |
| `DEVICE_INITRD` | `/app/device-initramfs.cpio.gz` | Simulated serial peer initramfs |
| `DEVLINK_PORT` | `4712` | Link controller control port |
| `RUNDIR` / `LOGDIR` | `/tmp/sie1100`, `/tmp/sie1100-logs` | Runtime sockets and logs |
