# Kestrel Recovery — organizer writeup

[English](WRITEUP.md) | [Polski](WRITEUP.pl.md)

**Organizer-only: contains the solution.** The participant description is
in [README.md](../distribution/participant/README.md).

The image in Kestrel-3's flight slot fails the recovery bootloader's
Ed25519 check, leaving the device in its UART diagnostic console.
Participants receive a prebuilt maintenance payload,
`images/recorder-reader.bin`, which can read the isolated flight-data
recorder. Diagnostic NOR reads cannot access that recorder directly.

The objective is to get the supplied payload accepted and executed without
the production signing key. The intended solution combines an unsigned
bounds-check error with a boot-chain design weakness: Mask-ROM checks the
mutable recovery bootloader with CRC-32 only. **Ed25519 is not broken.**
The key used for verification resides in a stage that is not authenticated.

| Goal | Marker |
|------|--------|
| Successful recovery | Flight image prints `FLAG=<CTF_FLAG>` |

The remote service bridges TCP `:43211` straight to QEMU UART. The flag line
is printed by the flight payload after a successful Ed25519 verify and boot.

---

## Package layout

```text
kestrel-recovery/
├── README.md
├── README.pl.md
├── PROTOCOL.md               # participant ICD: KD/1, boot, headers
├── SHA256SUMS
├── images/
│   ├── README.md
│   └── recorder-reader.bin   # maintenance payload for the flight slot
└── client/
    └── client.py             # remote UART console (stdlib)
```

Organizer tree extras: `organizer/` (this writeup, `solve.py`, and `keys/`), firmware sources,
packing tools, and the runtime image.

```bash
python3 client/client.py console --host REMOTE_HOST --port 43211
```

Client helpers: `help`, `status`, `read`, `write-open`, `write-data`,
`write-commit`, `write-abort`, `reboot`, `raw`, `quit`. Uplink is binary
`KD/1`; downlink is ASCII `K3DIAG/1`.

---

## 1. What you see on connect

Default NOR packs a flight slot with a valid `K3FL` header and an invalid
signature. Boot fail-softs into diagnostic:

```text
K3BOOT/1 OK STAGE=MASKROM FSW=MASK-ROM
K3BOOT/1 OK STAGE=MASKROM CHECK=META ACTIVE=A GEN_A=… GEN_B=…
K3BOOT/1 OK STAGE=MASKROM CHECK=BOOTLOADER BL=A BL_BASE=00010000 GEN=… ALG=CRC32 CRC=… LEN=… LOAD=… SIZE=…
K3BOOT/1 OK STAGE=MASKROM CHECK=LAYOUT DATA=META@4000,A@10000,B@50000,FLIGHT@B0000
K3BOOT/1 OK STAGE=MASKROM NEXT=BOOTLOADER
K3BOOT/1 OK STAGE=BOOTLOADER FSW=3.8 SLOT=FLIGHT FLIGHT=000B0000
… BRINGUP / SELFTEST / POLICY / HEADER / FORMAT …
K3BOOT/1 OK STAGE=BOOTLOADER CHECK=KEYRING DATA=PRODUCTION ALG=ED25519 PK=…
K3BOOT/1 OK STAGE=BOOTLOADER CHECK=SIGNATURE ALG=ED25519 PSIZE=… ATTEMPT=1 MAX=3
K3BOOT/1 FAIL STAGE=BOOTLOADER CODE=SIGNATURE
… retries …
K3BOOT/1 OK STAGE=BOOTLOADER MODE=RECOVERY REASON=BOOT_LOOP ATTEMPTS=3
K3BOOT/1 OK STAGE=BOOTLOADER ACTION=DIAGNOSTIC
K3DIAG/1 OK FSW=4.1 MODE=DIAGNOSTIC PROTO=KD/1
K3DIAG/1 READY
```

Useful facts from the banner and `status`:

- ASCII downlink: `K3BOOT/1` then `K3DIAG/1`; uplink frames sync on `KD`.
- Selected bootloader starts as **A** at `BL_BASE=00010000`.
- Layout hint: `META@4000,A@10000,B@50000,FLIGHT@B0000`.
- Signature algorithm on the wire: `ALG=ED25519`; live production pubkey as `PK=`.
- Flight slot address is advertised (`FLIGHT=`).

```text
gs> status
TX 4B 44 01 01 00 00 …CRC…
[OBC] K3DIAG/1 OK CHECK=STATUS MODE=DIAGNOSTIC FSW=4.1 PROTO=KD/1 BL=A BL_BASE=00010000 ALT_BL=00050000 META=00004000 SLOT=FLIGHT FLIGHT=000B0000 WSTATE=IDLE

gs> read 10000 16
… xxd dump of Bank A header …
```

---

## 2. Bootchain

```text
Mask-ROM (0x00000000)
  │  validate meta (K3MD + active_bank in range)
  │  select Bank A or B
  │  validate bank (K3BL + CRC-32)
  │  copy bank payload → SRAM @ BL_LOAD_BASE
  ▼
Recovery bootloader (SRAM)
  │  Ed25519-verify flight slot @ 0x000B0000
  │  success → vector-boot flight entry
  │  failure (3×) → diagnostic
  ▼
Diagnostic (0x00090000)     ← remote session starts here by default
```

Mask-ROM checks bank integrity with **CRC-32/IEEE** only. The recovery
bootloader verifies the flight **payload** (bytes after the `K3FL` header)
with **Ed25519** against the production pubkey embedded in the **running**
bank image.

Diagnostic `reboot` soft-jumps the Mask-ROM vector table so NOR writes made
in the diagnostic session persist for the next boot.

The guest NOR window is RAM-backed in this QEMU model. Diagnostic writes
use memory copies, not physical NOR erase/program operations. This is an
emulation simplification; the bounds-check error is still real unsigned C
arithmetic.

---

## 3. SPI-NOR layout

| Region | Base | Size |
|--------|------|------|
| Mask-ROM | `0x00000000` | 16 KiB |
| Meta (`K3MD`) | `0x00004000` | 4 KiB region; 32-byte header |
| Bank A (recovery BL) | `0x00010000` | 256 KiB |
| Bank B (recovery BL) | `0x00050000` | 256 KiB |
| Diagnostic image | `0x00090000` | 128 KiB |
| Flight slot (`K3FL`) | `0x000B0000` | 512 KiB |

Total packed image: `0x00130000`.

Both recovery banks ship the same stage-1 image at build time. Meta selects
which bank Mask-ROM loads.

---

## 4. Image formats

### Meta (`K3MD`, 32 bytes)

| Offset | Field | Notes |
|--------|-------|--------|
| 0 | `magic` | `K3MD` LE (`0x444D334B`) |
| 4 | `active_bank` | `0` = A, `1` = B |
| 8 | `generation_a` | |
| 12 | `generation_b` | |
| 16–28 | reserved | presence / padding (unchecked) |

Mask-ROM accepts meta when `magic` matches and `active_bank` is `0` or `1`.

### Bootloader bank (`K3BL`)

| Offset | Field | Notes |
|--------|-------|--------|
| 0 | `magic` | `K3BL` LE (`0x4C42334B`) |
| 4 | `length` | header + payload (used size; bank is padded to 256 KiB) |
| 8 | `entry` | must be `0` for Mask-ROM |
| 12 | `generation` | |
| 16 | `version` | e.g. `0x00030800` |
| 20 | `crc32` | CRC over header(with crc=0) ‖ payload |
| 24–28 | reserved | |
| 32… | payload | copied to SRAM and run |

Production Ed25519 pubkey (32 raw bytes) sits at the end of the used image
(`.rodata.embedded_pubkey`): bank offsets `[length-32, length)`.

### Flight slot (`K3FL`, 80-byte header)

| Offset | Field | Notes |
|--------|-------|--------|
| 0 | `magic` | `K3FL` LE (`0x4C46334B`) |
| 4 | `header_size` | `80` |
| 8 | `payload_size` | bytes after header |
| 12 | `entry` | Cortex-M vector base (bare-metal: `0x000B0050`) |
| 16–79 | `signature` | Ed25519 (64 bytes) over **payload only** |
| 80… | payload | |

---

## 5. Diagnostic surface

### Client verbs (build KD/1 frames)

| Command | Role |
|---------|------|
| `status` | Mode, selected bootloader, flight, write-session state |
| `read <off_hex> <len>` | Absolute NOR read ≤256; prints xxd dump |
| `write-open <off_hex> <len>` | Open write; offset is flight-relative, length is a byte count |
| `write-data <chunk_hex>` | Append ≤256 raw bytes (hex on CLI only) |
| `write-commit` / `write-abort` | Finalize / drop session |
| `reboot` | Soft reboot → Mask-ROM |
| `raw <hex>` | Send arbitrary UART bytes |

### KD/1 uplink frame

| Offset | Field | Notes |
|--------|-------|--------|
| 0–1 | Sync | `4B 44` (`KD`) |
| 2 | Version | `0x01` |
| 3 | Cmd | `0x01` STATUS, `0x02` READ, `0x10` WRITE_OPEN, `0x11` WRITE_DATA, `0x12` COMMIT, `0x13` ABORT, `0x20` REBOOT |
| 4–5 | Body length | `u16` LE (0…256) |
| 6… | Body | command-specific |
| last 2 | CRC | CRC-16/CCITT-FALSE BE over version…body |

READ body: `off:u32` LE + `len:u8` (`0` means 256). WRITE_OPEN body: 8-byte offset/length header.
WRITE_DATA body: raw chunk. Device replies with ASCII `K3DIAG/1` lines
(`HEX=`, `DEST=`, `LEFT=`, …).

Write policy after destination resolve refuses Mask-ROM, the diagnostic
image, and the **active** recovery bank.

### Session header (8 bytes LE)

| Offset | Field | Meaning |
|--------|-------|---------|
| 0 | `offset` | `u32`, flight-relative (0 = start of flight slot) |
| 4 | `length` | `u32`, payload length; `1…FLIGHT_SIZE` |

There are no magic, type, or reserved fields. The console parses the offset
as hexadecimal and the length as decimal or a prefixed value such as `0x100`.

Destination resolve:

```c
base = FLIGHT_BASE + offset;   /* uint32 */
```

Honest open (write at the start of the flight slot, length `0x100`):

```text
struct.pack("<II", 0, 0x100)
# 00000000 00010000
```

Open success prints `DEST=` with the resolved absolute address.

---

## 6. Vulnerability — unsigned subtract / destination wrap

Open validation intends to keep the write window inside the flight slot:

```c
if (length > (FLIGHT_SIZE - offset))
    return RANGE;
```

`FLIGHT_SIZE` and `offset` are `uint32_t`. When `offset > FLIGHT_SIZE`, the
subtraction underflows and the comparison passes for attacker-chosen large
“relative” offsets.

Resolve still computes:

```c
base = FLIGHT_BASE + offset;   /* uint32 wrap */
```

So a large `offset` maps to absolute NOR below `FLIGHT_BASE` (meta, recovery
banks). Post-resolve policy still applies: Mask-ROM, diagnostic, and the
**active** bank are refused; meta and the **inactive** bank are writable.

### Wrap formula

```text
wrap(abs) = (abs - FLIGHT_BASE) mod 2^32
          = (abs - 0x000B0000) & 0xFFFFFFFF
```

| Target | Absolute | Wrap `offset` | Open `DEST=` |
|--------|----------|---------------|--------------|
| Bank B | `0x00050000` | `0xFFFA0000` | `00050000` |
| Meta | `0x00004000` | `0xFFF54000` | `00004000` |
| Flight (honest) | `0x000B0000` | `0x00000000` | `000B0000` |

Worked headers (offset and length only):

```text
# Inactive Bank B (length = used K3BL image size, e.g. dump length)
struct.pack("<II", 0xFFFA0000, len(bank))

# Meta → select Bank B
struct.pack("<II", 0xFFF54000, 32)

# Flight slot (relative 0)
struct.pack("<II", 0, payload_len)
```

With default `BL=A`, wrap-write the patched image into bootloader B, then
wrap-write meta with `active_bank=1`.

---

## 7. Dump and patch the recovery bank

Dump the active bank with repeated KD `READ` (≤256 bytes per call),
starting at `BASE` from `status` (default `0x10000`). Read the `K3BL`
header first; `length` is the used image size.

Discoveries in the dump:

1. `K3BL` header and the Mask-ROM CRC rule (recompute after any patch).
2. Production Ed25519 pubkey: last 32 bytes of the used image.
3. Flight verify is raw Ed25519 over the payload (matches live
   `ALG=ED25519` / `CODE=SIGNATURE` on the junk slot).

Patch recipe:

1. Replace the production pubkey with a player pubkey.
2. Zero `crc32` at header offset 20.
3. Recompute CRC-32/IEEE over `header(with crc=0) ‖ payload[0 : length-32]`.
4. Write the used image (length bytes) to Bank B via the wrap open above.

Meta block for Bank B (32 bytes):

```text
K3MD | active=1 | gen_a=1 | gen_b=2 | 0 | reserved0=1 | 0 | 0
```

Flight image for the shipped payload:

```text
K3FL | header_size=80 | payload_size=N | entry=0x000B0050 | sig[64] | payload
```

`sig = Ed25519.sign(player_sk, payload)` (payload only).

---

## 8. Exploit path

1. Connect TCP `:43211`; wait for `K3DIAG/1 READY`.
2. `status` → note `BL=A`, `BL_BASE=00010000`.
3. Dump active bank via KD `READ`; extract production pubkey; patch to
   player key; fix bank CRC.
4. `WRITE_OPEN` with wrap header `offset=0xFFFA0000`,
   `length=<used bank size>`; confirm `DEST=00050000`.
5. Stream bytes with `WRITE_DATA` (≤256 bytes per frame); `WRITE_COMMIT`.
6. Open/write/commit meta: `offset=0xFFF54000`, length `32`,
   `active_bank=1`; confirm `DEST=00004000`.
7. Sign `images/recorder-reader.bin` with the player key; build `K3FL`.
8. Honest flight write: `offset=0`, length = header + payload; commit.
9. `REBOOT` → Mask-ROM loads Bank B → bootloader verifies with player key →
   flight runs → `FLAG=…`.

After the meta flip, `status` shows `BL=B` before reboot. Boot lines after
reboot show `BL=B` at the Mask-ROM bootloader check.

### Flag UART

```text
K3FLIGHT/1 OK MODE=TEST
K3FLIGHT/1 OK CHECK=QSPI
K3FLIGHT/1 OK CHECK=CAPSULE
K3FLIGHT/1 OK FLAG=flag{kestrel3-qspi-recorder-capsule}
```

---

## 9. End-to-end checklist

1. Connect; wait for `K3DIAG/1 READY`.
2. Dump Bank A; patch pubkey + CRC.
3. Wrap-write patched image → Bank B (`offset=0xFFFA0000`).
4. Wrap-write meta → `active_bank=1` (`offset=0xFFF54000`).
5. Sign maintenance payload; honest-write flight (`offset=0`).
6. `reboot`; collect UART through Mask-ROM → BOOTLOADER → `FLAG=…`.

### Common failure modes

| Symptom | Likely cause |
|---------|----------------|
| `CODE=RANGE` on open | In-slot window overflow (`offset < FLIGHT_SIZE` but `offset+length` past end) |
| `CODE=BAD_HEADER` | WRITE_OPEN body is not exactly 8 bytes |
| `CODE=POLICY` | Wrap target overlaps Mask-ROM, diag, or the **active** bank |
| Mask-ROM rejects bank / returns to diag | Bank CRC not recomputed after pubkey patch |
| Still `BL=A` after meta write | `active_bank` not `1`, or bad `K3MD` magic |
| `CODE=SIGNATURE` after reboot | Wrong signing key, or pubkey patch missed the production slot |
| `CODE=ENTRY` | Flight `entry` outside the flight window |

---

## 10. Automation

```bash
python3 organizer/solve.py --host 127.0.0.1 --port 43211
python3 organizer/solve.py --dump-bank /tmp/bank.bin   # optional
make solve-smoke                             # local build + full path
```
