# UART proxy service

The Challenge-1 UART proxy and its QEMU session helpers form one service.
Implementation lives under `src/`, with `qemu_uart/` as an internal package.
All service tests live under `tests/`.

From the challenge root:

```bash
make runtime-test
make verifier
```

See the [runtime guide](../../runtime/README.md) for deployment.

## Layout

| Path | Role |
|------|------|
| `src/qemu_uart/` | the internal QEMU launcher package |
| `src/qemu.py` | the proxy's own use of that launcher |
| `src/proxy.py` | the TCP listener and session handling |
| `src/ltcp.py`, `src/diag.py` | the protocol framing and the flag checks |

The proxy configures the internal launcher with the mission seed and the
ready marker; the protocol and flag checks stay in the proxy.
