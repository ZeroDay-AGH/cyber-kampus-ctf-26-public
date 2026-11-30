# Lost Telecommand

## Kestrel-3

At 04:17 UTC, **Kestrel-3** stopped responding through its primary flight
computer. After nineteen months of routine Earth observation, a radiation
event over the South Atlantic Anomaly corrupted **sector 3** of the flight
image. Error correction failed, the processor faulted, and the spacecraft
entered safe-hold.

Mission control switched to the **backup on-board computer**: an Arm
Cortex-M3 running flight software 3.7. It responds over LTCP, a small serial
telecommand protocol, but normal operations have not resumed.

The next step is to enter the backup computer's **diagnostic mode**, which
does not load the damaged primary image. The required commands were never
exposed in the operator interface, and the procedure was lost after
integration testing. All that remains is an archived firmware binary and a
stale test packet that the current image rejects.

Recover the missing telecommand. Verify it locally, then send it to the
spacecraft.

---

## Package

```text
lost-telecommand/
├── README.md
├── SHA256SUMS
├── firmware/
│   └── obc.elf          # stripped ARMv7-M ELF (QEMU mps2-an385)
├── groundstation.py     # UART console (stdlib only)
└── run.sh               # ./run.sh [--debug] [--gdb-port N] [--uart-port N]
```

QEMU's `mps2-an385` machine provides a local test environment for the
Cortex-M3 image; it does not represent the flight hardware.

## Local OBC

```bash
./run.sh
```

Console commands: `help`, `status`, `probe`, `raw HEX`, `quit`.

Successful diagnostic entry prints `LOCAL_PROOF_OK`. This is **not** the
event flag; it confirms that the local firmware accepted the telecommand.

## Remote spacecraft

The hosted endpoint shown on the challenge page is **TLS-wrapped**. Either
speak LTCP over the raw TLS socket:

```bash
ncat --ssl <host> <port>
# or
openssl s_client -quiet -connect <host>:<port>
```

or bridge the plain-TCP ground station through a local TLS tunnel:

```bash
ncat -lk 127.0.0.1 43210 -c "ncat --ssl <host> <port>" &   # plain local port -> TLS to the endpoint
python3 groundstation.py console --host 127.0.0.1 --port 43210
```

Each connection starts a fresh OBC with a random `SEED=...` in its banner.
Prepare the diagnostic telecommand for that session, send it with `raw`,
then request `status`. Once the verifier confirms diagnostic entry and
receives `MODE=DIAGNOSTIC` from the OBC, it returns the flag on the same
connection.

## Debug

```bash
./run.sh --debug
python3 groundstation.py console
gdb-multiarch firmware/obc.elf
```

Optional: `--gdb-port 1234`, `--uart-port 43210`. Stop the halted QEMU with
`./run.sh --stop`.