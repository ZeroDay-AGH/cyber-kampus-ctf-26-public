# Private UART proxy runtime

The runtime runs the organizer firmware under QEMU via
the UART proxy's internal [`qemu_uart`](../services/uart-proxy/src/qemu_uart) package.
Each TCP connection to port 43210 gets a fresh random mission seed.

The proxy passes UART traffic and injects the flag only once the client has
proved diagnostic entry for that session. The exact conditions are in
[organizer/WRITEUP.md](../organizer/WRITEUP.md).

Valid `SET_MODE RUNNING` (`0x20` / payload `0x02`) frames are intercepted by the
proxy for immersion: they are not forwarded to QEMU, and the client receives a
synthetic panic dump.

## Runtime env

- `CTF_FLAG` (required)
- `FIRMWARE_ELF` (default `/app/firmware/obc.organizer.elf` in the image)
- `LISTEN_HOST` / `LISTEN_PORT` (default `0.0.0.0:43210`)
- `HEALTH_HOST` / `HEALTH_PORT` (default `0.0.0.0:8080`)
- `MAX_SESSIONS` (default `4`)
- `QEMU_BINARY` (default `qemu-system-arm`)

## Local smoke

The service implementation and tests live under `services/uart-proxy/`.
`runtime/` contains the Dockerfile and the shared local/container entrypoint.
From the challenge root:

```bash
make build
CTF_FLAG='flag{test}' \
  FIRMWARE_ELF=build/firmware/obc.organizer.elf \
  bash runtime/entrypoint.sh
```

`make verifier` remains the build-and-launch shortcut. Run the service tests
with `make runtime-test` (including QEMU helper tests); `make verifier-test`
and `make common-test` remain compatibility aliases.
The local participant firmware workflow remains `make run` and `make debug`
(stop a debug instance with `build/runtime/run.sh --stop`).

Connect with:

```bash
nc 127.0.0.1 43210
# or: python3 services/groundstation/src/groundstation.py console --host 127.0.0.1 --port 43210
```

## Runtime image

The multi-stage Dockerfile compiles the organizer firmware from the
Challenge-1 source tree and packages the runtime. Build it from the challenge
root, which is the Docker build context:

```bash
make runtime-image
```

`make verifier-image` remains an alias for compatibility. Equivalent manual
steps:

```bash
docker build --file runtime/Dockerfile \
  --tag lost-telecommand-verifier:latest .
```

```bash
docker run --rm -p 43210:43210 -p 8080:8080 \
  -e CTF_FLAG='flag{example}' \
  lost-telecommand-verifier:latest
```

If QEMU dies immediately inside Docker on some hosts, retry with:

```bash
docker run --rm --security-opt seccomp=unconfined \
  -p 43210:43210 -p 8080:8080 \
  -e CTF_FLAG='flag{example}' \
  lost-telecommand-verifier:latest
```
