# Kestrel Recovery

## Kestrel-3

Three days after the anomaly, **Kestrel-3** remains in recovery. The image
in its flight slot fails the recovery bootloader's checks, so startup falls
back to a diagnostic maintenance console.

The boot order is fixed: Mask-ROM selects a recovery bootloader; that
bootloader checks the flight image before handing over control. The
production signing material needed for a normal replacement image is
unavailable to the team.

Your kit includes a **maintenance payload** that can read the **isolated
flight-data recorder**. The diagnostic console cannot read that recorder
directly. You do not need to write a recorder driver: your task is to get
the supplied payload **accepted and executed in the flight slot**, then
retrieve the flag it reports.

An engineer tracked down a forgotten artifact server from the integration
campaign and recovered a copy of the diagnostic FSW image. It matches the
image currently running on the vehicle.

---

## On-board NOR (sketch)

Absolute offsets in the guest NOR window:

| Region | Base | Size |
|--------|------|------|
| Mask-ROM | `0x00000000` | 16 KiB |
| Bootloader-select meta | `0x00004000` | 4 KiB |
| Recovery bootloader A | `0x00010000` | 256 KiB |
| Recovery bootloader B | `0x00050000` | 256 KiB |
| Diagnostic FSW | `0x00090000` | 128 KiB |
| Flight slot | `0x000B0000` | 512 KiB |

Integration burned matching recovery bootloaders into both slots. Meta picks
which one is live.

---

## Package

```text
kestrel-recovery/
├── README.md
├── PROTOCOL.md               # UART / KD/1 / boot / image headers
├── SHA256SUMS
├── firmware/
│   └── diag.elf              # stripped ARMv7-M diagnostic FSW ELF
├── images/
│   ├── README.md
│   └── recorder-reader.bin   # maintenance payload for the flight slot
└── client/
    └── client.py             # remote UART console (stdlib only)
```

## Remote diagnostic console

The hosted endpoint shown on the challenge page is **TLS-wrapped**. Either
speak the protocol over the raw TLS socket (`ncat --ssl <host> <port>` or
`openssl s_client -quiet -connect <host>:<port>`), or bridge the plain-TCP
console through a local TLS tunnel:

```bash
ncat -lk 127.0.0.1 43211 -c "ncat --ssl <host> <port>" &   # plain local port -> TLS to the endpoint
python3 client/client.py console --host 127.0.0.1 --port 43211
```

Client commands: `help`, `status`, `read OFF LEN`, `write-open OFF LEN`,
`write-data HEX`, `write-commit`, `write-abort`, `reboot`, `raw HEX`, `quit`.

`read` prints an xxd-style dump of returned bytes.

The wire format, the boot order, the NOR map and the on-flash headers are
in [`PROTOCOL.md`](PROTOCOL.md).
