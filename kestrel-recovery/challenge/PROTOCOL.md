# Kestrel Recovery — interface note

Maintenance note for the diagnostic UART and the fixed boot order.

Multi-byte integer fields on the wire and in NOR image headers are
**little-endian** unless noted. Telemetry lines are ASCII.

---

## 1. Boot order

```text
Mask-ROM
  │  consult bootloader-select meta
  │  load / validate the selected recovery bootloader
  │  hand off to that stage-1 image
  ▼
Recovery bootloader (stage-1)
  │  inspect the flight slot
  │  cryptographic check of the flight payload
  │  success → boot flight entry
  │  failure (retries exhausted) → diagnostic
  ▼
Diagnostic FSW
  │  KD/1 uplink, K3DIAG/1 downlink
  │  reboot → restart at Mask-ROM
```

Remote sessions start in **diagnostic** because the default flight image does
not pass stage-1 checks. `reboot` soft-restarts the chain from Mask-ROM so
any NOR updates made in the session are visible on the next boot.

Line prefixes:

| Prefix | Source |
|--------|--------|
| `K3BOOT/1` | Mask-ROM / recovery bootloader |
| `K3DIAG/1` | Diagnostic |
| `K3FLIGHT/1` | Flight payload (if it runs) |

---

## 2. Guest NOR map

Absolute offsets in the guest NOR window:

| Region | Base | Size |
|--------|------|------|
| Mask-ROM | `0x00000000` | 16 KiB |
| Bootloader-select meta | `0x00004000` | 4 KiB |
| Recovery bootloader A | `0x00010000` | 256 KiB |
| Recovery bootloader B | `0x00050000` | 256 KiB |
| Diagnostic FSW | `0x00090000` | 128 KiB |
| Flight slot | `0x000B0000` | 512 KiB |

Meta selects which recovery bootloader is live. Integration burned matching
stage-1 images into both slots.

---

## 3. UART link model

| Direction | Encoding |
|-----------|----------|
| Host → OBC (uplink) | Binary frames, sync `KD`, version `0x01` |
| OBC → host (downlink) | ASCII lines (`K3BOOT/1` / `K3DIAG/1` / …) |

There is no interactive shell prompt. After boot, diagnostic prints a short
banner (including `PROTO=KD/1`) and `K3DIAG/1 READY`, then waits for frames.

The shipped `client/client.py` builds KD frames for common operations.
`raw HEX` sends arbitrary bytes if you assemble frames yourself.

Default remote port: **43211**.

---

## 4. Downlink line shape

```text
K3DIAG/1 OK CHECK=STATUS MODE=DIAGNOSTIC …
K3DIAG/1 ERR CODE=CRC
K3DIAG/1 READY
```

Common tokens:

| Token | Meaning |
|-------|---------|
| `OK` / `ERR` | Outcome |
| `CHECK=` | Subsystem / operation |
| `DATA=` | Operation detail |
| `CODE=` | Error code on `ERR` lines |
| `HEX=` | Hex dump of read data |
| `DEST=` / `OFF=` / `LEN=` / `LEFT=` | Address / length fields on EEPROM replies |

Boot lines use `STAGE=` and `CHECK=` in the same style.

---

## 5. KD/1 uplink frame

```text
Offset  Size  Field
------  ----  -----
0       2     Sync          0x4B 0x44  ('K' 'D')
2       1     Version       0x01
3       1     Command       see table below
4       2     Body length   u16 LE, 0…256
6       N     Body          N = body length
6+N     2     CRC           CRC-16/CCITT-FALSE, big-endian
```

CRC covers **version + command + length + body** (not the sync bytes).
Polynomial `0x1021`, init `0xFFFF`, no final XOR (CCITT-FALSE).

### Commands

| Cmd | Name | Body |
|-----|------|------|
| `0x01` | STATUS | empty |
| `0x02` | READ | `off:u32` LE + `len:u8` |
| `0x10` | WRITE_OPEN | 8-byte session header |
| `0x11` | WRITE_DATA | raw chunk (1…256 bytes) |
| `0x12` | WRITE_COMMIT | empty |
| `0x13` | WRITE_ABORT | empty |
| `0x20` | REBOOT | empty |

**READ** — absolute offset inside the guest on-board NOR window (meta,
recovery bootloaders, flight slot). Wire `len` is one byte: `1…255` literal,
`0` means **256**. Reply includes `HEX=`. Other address spaces (including
external buses) are not reachable through this command.

**WRITE_*** — session: open → data chunks → commit (or abort). Commit
requires the opened length to be filled exactly.

### Client verbs → commands

| Console | Frame |
|---------|--------|
| `status` | STATUS |
| `read OFF LEN` | READ (`OFF` hex, `LEN` 1…256) |
| `write-open OFF LEN` | WRITE_OPEN (`OFF` hex, flight-relative; `LEN` byte count) |
| `write-data HEX` | WRITE_DATA |
| `write-commit` | WRITE_COMMIT |
| `write-abort` | WRITE_ABORT |
| `reboot` | REBOOT |
| `raw HEX` | passthrough (no framing) |

`read` also prints an xxd-style dump of returned bytes.

### Minimal STATUS frame (example)

```text
4B 44          sync KD
01             version
01             STATUS
00 00          body length 0
13 14          CRC-16 BE over {01 01 00 00}
```

---

## 6. EEPROM write session header

WRITE_OPEN carries an 8-byte little-endian header:

| Offset | Size | Field | Notes |
|--------|------|-------|--------|
| 0 | 4 | `offset` | offset relative to the start of the flight slot |
| 4 | 4 | `length` | total bytes for this session |

There are no magic, type, or reserved fields. In the console, `OFF` is parsed
as hexadecimal; `LEN` is decimal or uses a prefix such as `0x` for hexadecimal.

Example — open 256 bytes at the start of the flight slot:

```text
write-open 0 256
```

The corresponding WRITE_OPEN body is:

```python
import struct
struct.pack("<II", 0, 0x100)
# 00 00 00 00  00 01 00 00
```

Rejected opens and writes return `K3DIAG/1 ERR` with a `CODE=` (for example
`RANGE`, `POLICY`, `BAD_HEADER`, `STATE`, `BUSY`, `LENGTH`). Framing mistakes
use codes such as `CRC`, `VERSION`, `COMMAND`, `PAYLOAD`.

---

## 7. Flight slot image (`K3FL`)

The kit ships `images/recorder-reader.bin` as a **bare** Cortex-M payload for
the flight region (linked entry `0x000B0050`). It is not a complete slot
image by itself. Stage-1 expects a flight window laid out as:

| Offset | Field |
|--------|--------|
| 0 | `magic` = `K3FL` (`0x4C46334B`) |
| 4 | `header_size` — `80` |
| 8 | `payload_size` — bytes after the header |
| 12 | `entry` — Cortex-M vector base |
| 16…79 | Ed25519 signature (64 bytes) over the **payload only** |
| 80… | payload |

Stage-1 verifies that signature with **Ed25519** against the vehicle’s
production public key. That key is a raw **32-byte** value embedded in the
**selected recovery bootloader** image (not shipped separately). Boot
telemetry prints it on the keyring line as `PK=` (64 hex digits) together
with `ALG=ED25519`, so after a NOR dump of the live bootloader you can
locate the same 32 bytes in the image.

---

## 8. Recovery bootloader image (`K3BL`)

Mask-ROM loads the selected recovery bootloader from NOR. The used image
starts with a 32-byte little-endian header:

| Offset | Field |
|--------|--------|
| 0 | `magic` = `K3BL` (`0x4C42334B`) |
| 4 | `length` — used size (header + payload), ≤ bank size |
| 8 | `entry` — must be `0` for Mask-ROM |
| 12 | `generation` |
| 16 | `version` |
| 20 | `crc32` |
| 24…28 | reserved |
| 32… | payload copied to SRAM |

Integrity is **CRC-32/IEEE** over `header(with crc32 held at 0) ‖ payload`
(bytes `[32, length)`). Boot telemetry reports `ALG=CRC32` and the stored
`CRC=` / `LEN=` on a successful Mask-ROM bootloader check.

---

## 9. Typical console session

1. Connect; wait for `K3DIAG/1 READY`.
2. `status` for mode / selected bootloader / flight hints from telemetry.
3. `read` / write-session commands as needed for maintenance.
4. `reboot` and watch `K3BOOT/1` (and, on success, flight lines).
