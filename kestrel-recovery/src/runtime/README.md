# Challenge-2 runtime container

Runs the full NOR boot image under `qemu-system-arm` with an isolated **QSPI
recorder** (`m25p80` on PL022 SSI) and exposes UART on TCP port **43211**.

The boot chain (mask-ROM → recovery bootloader → diagnostic console) is
described in the participant's
[PROTOCOL.md](../distribution/participant/PROTOCOL.md). The container ships
the default junk flight slot, so the chain lands in the diagnostic console.

There is no Python UART proxy. The entrypoint packs the recorder capsule from
`CTF_FLAG` at start, then attaches that image to QEMU. Diagnostic FSW has no
dump path to the recorder; the controller map lives only in the rescue image
(`organizer/qspi_map.h`), not in the bootloader or diagnostic banks.

## Build

From the challenge root. The multi-stage Dockerfile compiles the firmware,
packs the NOR image, and copies only the runtime artifact into the final
image. The flag is **not** baked into the image:

```bash
make runtime-image
```

`make verifier-image` is the same target. A bare Docker build also works
from the challenge root:

```bash
docker build --file runtime/Dockerfile --tag kestrel-recovery:latest .
```

## Cleanup

`make clean` removes compiled outputs, local runtime staging, participant
packages. It does not remove firmware
sources or files from `DOCKER_CONTEXT`.

`make clean-all` additionally removes `build/`. Both targets preserve
the organizer signing keys under `organizer/keys/`.

## Run

`CTF_FLAG` is required (same contract as Challenge-1). `FLAG` is accepted as a
fallback name.

```bash
docker run --rm -e CTF_FLAG='flag{kestrel3-qspi-recorder-capsule}' \
  -p 43211:43211 kestrel-recovery:latest
```

Connect with the remote client:

```bash
python3 client/client.py console --host 127.0.0.1 --port 43211
```

If QEMU dies immediately inside Docker on some hosts:

```bash
docker run --rm --security-opt seccomp=unconfined \
  -e CTF_FLAG='flag{kestrel3-qspi-recorder-capsule}' \
  -p 43211:43211 kestrel-recovery:latest
```

Local QEMU without Docker:

```bash
CTF_FLAG='flag{kestrel3-qspi-recorder-capsule}' make run
```

## Env

| Variable | Default | Role |
| --- | --- | --- |
| `CTF_FLAG` | (required) | Incident capsule flag packed into the QSPI recorder at start |
| `FLAG` | | Fallback if `CTF_FLAG` is unset |
| `NOR_IMAGE` / `FIRMWARE_ELF` | `/app/firmware/nor.bin` | Packed NOR boot image |
| `RECORDER_IMAGE` | `/tmp/kestrel-recorder.img` | Packed QSPI recorder (1 MiB, written at start) |
| `UART_HOST` | `0.0.0.0` | Serial TCP bind address |
| `UART_PORT` | `43211` | Serial TCP port |
| `QEMU_BINARY` | `qemu-system-arm` | QEMU binary name |
| `QEMU_MACHINE` | `mps2-an385` | QEMU machine |
| `QSPI_DEVICE` | `m25p80` | SPI-NOR model |
| `QSPI_BUS` | `ssi` | PL022 SSI bus name |
| `PACK_RECORDER` | (auto) | Path to `pack_recorder.py` |
| `PYTHON` | `python3` | Interpreter used to pack the recorder |
