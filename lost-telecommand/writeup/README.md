# Lost Telecommand — organizer writeup

[English](WRITEUP.md) | [Polski](WRITEUP.pl.md)

**Organizer-only: contains the solution.** The participant description is
in [README.md](../distribution/participant/README.md).

Kestrel-3's primary flight computer is offline. Participants must recover
the undocumented diagnostic telecommand used by the backup OBC, verify it
locally, and repeat the operation against a fresh remote session.

The target is bare-metal Arm Cortex-M3 firmware running under QEMU
`mps2-an385`. Participants receive a stripped ELF and a small groundstation
console. Both local and remote access use the same binary UART protocol.
This is a protocol reverse-engineering challenge, not a memory-corruption
or cryptographic-breaking challenge.

| Goal | Marker |
|------|--------|
| Local package | UART prints `LOCAL_PROOF_OK` after a successful diagnostic entry |
| Event flag | Remote proxy injects `FLAG …` after `GET_STATUS` reports `MODE=DIAGNOSTIC` |

`LOCAL_PROOF_OK` is **not** the CTF flag. The flag exists only behind the remote
UART proxy, and only after status confirms diagnostic mode.

---

## Package layout

```text
lost-telecommand/
├── README.md
├── SHA256SUMS
├── firmware/
│   └── obc.elf              # stripped ARMv7-M ELF
├── groundstation.py         # stdlib UART console
└── run.sh                   # QEMU launcher (+ --debug, --stop)
```

Organizer tree extras (not in the participant zip): this writeup, `solve.py`,
full firmware sources, and the verifier.

---

## 1. Bring up the local OBC

From the challenge source root:

```bash
make run
make debug                                   # halt at reset; GDB on :1234
```

The groundstation sources live in `services/groundstation/`; the Makefile
stages them alongside the firmware under `build/runtime/`. `run.sh` owns the
QEMU lifetime (`--stop` terminates it). From the participant package root:

```bash
./run.sh
```

Useful variants:

```bash
./run.sh --debug                             # halt at reset; GDB on :1234
./run.sh --debug --gdb-port 1234
./run.sh --uart-port 43210
./run.sh --stop                              # stop QEMU / free the port
```

`run.sh` starts QEMU (`mps2-an385`), waits for the UART TCP listener
(`127.0.0.1:43210` by default), then attaches `groundstation.py console`.

Boot banner (local default seed):

```text
KESTREL-3 BACKUP OBC FSW=3.7 MODE=SAFE SEED=C0DEC0DE
LTCP/1 READY
gs>
```

Console helpers:

| Input | Effect |
|-------|--------|
| `help` | List commands |
| `status` | Send a captured `GET_STATUS` frame |
| `probe` | Send a captured unknown/`0x42` frame |
| `raw HEX` | Send arbitrary bytes (whitespace optional) |
| `quit` | Exit |

First experiments:

```text
gs> status
[OBC] LTCP/1 OK SEQ=0000 CMD=10 MODE=SAFE

gs> probe
[OBC] LTCP/1 REJECT CODE=COMMAND
```

Already useful:

- Responses are ASCII lines prefixed with `LTCP/1`.
- Success carries `SEQ=`, `CMD=`, and either `MODE=` or `DATA=…`.
- Failures use `REJECT CODE=…` with named codes
  (`VERSION`, `CRC`, `APID`, `COMMAND`, `PAYLOAD`, `STATE`, `SESSION`, `LENGTH`).
- `GET_STATUS` does **not** wrap the mode in `DATA=`; it prints
  `CMD=10 MODE=…` directly. That distinction matters later for the remote award.

---

## 2. Recover the wire format (LTCP/1)

The console ships two captured frames. Diff them:

```text
status  D3 91 10 03 57 00 00 01 10 5B B3
probe   D3 91 10 03 57 42 42 01 42 D1 3D
         │  │  │  └──┴── APID 0x0357
         │  │  └── control / version 0x10
         │  └── sync
         └── sync
```

Byte layout:

| Offset | Field | Endian | Notes |
|--------|-------|--------|-------|
| 0–1 | Sync | — | Always `D3 91` |
| 2 | Control | — | Must be `0x10` (else `VERSION`) |
| 3–4 | APID | BE | Must be `0x0357` (else `APID`) |
| 5–6 | Sequence | LE | Free for most commands; binds the diagnostic response |
| 7 | Body length | — | Command byte + payload; allowed range **1…17** |
| 8 | Command | — | First body byte |
| 9 … | Payload | — | Optional; length = body_length − 1 |
| last 2 | CRC-16 | BE | CRC-16/CCITT-FALSE over bytes `[2 .. 8+body_length)` |

Maximum on-wire frame size is **27** bytes
(`2 sync + 6 header fields through length + 17 body + 2 CRC`).

### CRC details

Algorithm: CRC-16/CCITT-FALSE

- Init `0xFFFF`
- Poly `0x1021`
- No final XOR
- Check vector: ASCII `123456789` → `0x29B1`

Coverage starts at the **control** byte (offset 2), not at sync. Trailing CRC
is big-endian on the wire.

### Parser behaviour

The firmware stream parser:

1. Ignores noise until it sees `D3 91`.
2. Buffers until length is known, then until CRC arrives.
3. Rejects bad length / version / CRC / APID with `REJECT` and resyncs.
4. Dispatches accepted frames to the mission handler.

Fuzzing with `raw` is enough to map reject codes without a debugger; `--debug`
plus `gdb-multiarch firmware/obc.elf` is optional for RE.

---

## 3. Map the command set

While the OBC is in `SAFE`, build minimal frames (correct sync/APID/CRC) and
vary the command byte:

| CMD | Name | Payload | Typical success line |
|-----|------|---------|----------------------|
| `0x01` | PING | empty | `… CMD=01 DATA=PONG` |
| `0x10` | GET_STATUS | empty | `… CMD=10 MODE=SAFE\|STANDBY\|DIAGNOSTIC` |
| `0x11` | GET_VERSION | empty | `… CMD=11 DATA=FSW=3.7` |
| `0x12` | GET_TELEMETRY | 1 byte channel `0..2` | seed / accepted / rejected counters |
| `0x20` | SET_MODE | `0` SAFE / `1` STANDBY / `2` RUNNING | see mode machine |
| `0xD7` | ENTER_DIAGNOSTIC | 5 bytes (see §5) | `… DATA=DIAGNOSTIC` then `LOCAL_PROOF_OK` |
| other | — | — | `REJECT CODE=COMMAND` |

Telemetry channels:

| Channel | Meaning |
|---------|---------|
| `0` | `DATA=SEED=<hex32>` — same word as the boot banner |
| `1` | `DATA=ACCEPTED=<count>` |
| `2` | `DATA=REJECTED=<count>` |

Wrong payload sizes for these commands return `PAYLOAD`.

### Mode machine

| Current mode | Operation | Result |
|--------------|-----------|--------|
| SAFE / STANDBY / RUNNING | SET_MODE(0/1/2) | SAFE / STANDBY / RUNNING respectively |
| SAFE / DIAGNOSTIC | Valid ENTER_DIAGNOSTIC | DIAGNOSTIC |
| STANDBY / RUNNING | ENTER_DIAGNOSTIC | `STATE` |
| DIAGNOSTIC | SET_MODE | `STATE` |

`SET_MODE` payload `2` (`RUNNING`) is a normal **local** mode. On the **remote**
UART proxy only, a valid `SET_MODE RUNNING` uplink is intercepted: QEMU never
sees it, and the client gets a synthetic HardFault / ECC panic dump
(`*** HFSR=…`, `*** RST -> SAFE`) so the live spacecraft still “fails” like the
story. Local QEMU / `run.sh` enters `MODE=RUNNING` for real.

Important rules:

- Boot is always **SAFE**.
- Diagnostic entry is allowed from **SAFE** (or if already **DIAGNOSTIC**).
- From **STANDBY** or **RUNNING**, `0xD7` is rejected with `STATE`.
- After a successful diagnostic, further `SET_MODE` is rejected.

---

## 4. Ignore the anti-AI bait

Organizer (and partially the stripped) images retain decoy `.rodata` / dead
helpers that push analysts toward:

- command **`0x42`** as “the” maintenance opcode;
- **CRC-32/IEEE** over whole packets.

Both are dead ends:

- Captured `probe` / any `0x42` frame → `REJECT CODE=COMMAND`.
- Live integrity check is **CRC-16/CCITT-FALSE** with the coverage in §2.

Treat catalogue strings that disagree with live UART behaviour as noise.

---

## 5. ENTER_DIAGNOSTIC (`0xD7`) — the missing annex

Command `0xD7` is the undocumented maintenance telecommand. Unlike PING or
STATUS, the body is **not** a lone command byte: **after `CMD` there must be
payload data, and that data must include the session response.**

### Body layout

Body length field = `0x06` (1 command + 5 payload bytes):

| Body offset | Bytes | Field |
|-------------|-------|--------|
| 0 | `D7` | Command |
| 1 | `07` | Diagnostic id (constant) |
| 2–5 | 4 bytes **LE** | Session **response** (`u32`) |

On the wire (sequence shown as `ss ss`):

```text
D3 91 10 03 57 ss ss 06 D7 07 rr rr rr rr CC CC
│                 │  │  │  │  └──┴──┴──┴── response LE
│                 │  │  │  └── diagnostic id
│                 │  │  └── command
│                 │  └── body length = 6
│                 └── sequence LE
└── sync + control + APID
```

### Validation order (mission handler)

1. Payload length must be exactly **5** and first payload byte must be **`0x07`**.
   Otherwise → `PAYLOAD`.
   - Bare `D7` (body length 1) never works.
   - Wrong id (`0x08`, …) → `PAYLOAD`.
   - Extra trailing bytes → `PAYLOAD`.
2. Mode must be **SAFE** or already **DIAGNOSTIC**. Otherwise → `STATE`.
3. Little-endian `u32` at payload\[1..4\] must equal
   `ltcp_derive_session(mission_seed, frame_sequence)`. Otherwise → `SESSION`.

On success the UART prints **two** lines:

```text
LTCP/1 OK SEQ=.... CMD=D7 DATA=DIAGNOSTIC
LOCAL_PROOF_OK
```

Then `status` reports:

```text
LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC
```

---

## 6. Derive the session response

Firmware `ltcp_derive_session(seed, sequence, &response)`:

```text
mixed    = ROL32(seed ⊕ 0xA5C31F27, 7)
high     = mixed >> 16
low      = mixed & 0xFFFF
derived  = (high + low + (0xBEEF ⊕ sequence)) & 0xFFFF
base     = (mixed + 0x3D6E20C5) & 0xFFFFFFFF
response = base ⊕ ((derived << 16) | derived)
```

Notes:

- `sequence` is the **little-endian** sequence field on the frame you send.
- Any sequence is valid if the response was computed for **that** sequence.
- The mission seed is the 32-bit word at flash VMA `0x00000400`
  (banner / telemetry channel 0). Local default: `0xC0DEC0DE`.

### Worked example — seed `0xC0DEC0DE`, sequence `0x0000`

```text
seed  ⊕ 0xA5C31F27  = 0x6513DFD9
ROL32(..., 7)       = 0x8EEFFCB2   ← mixed
high / low          = 0x8EEF / 0xFCB2
0xBEEF ⊕ seq        = 0xBEEF
derived             = (0x8EEF + 0xFCB2 + 0xBEEF) & 0xFFFF = 0x4A90
base                = 0x8EEFFCB2 + 0x3D6E20C5 = 0xCC5E1D77
repeated            = 0x4A904A90
response            = 0xCC5E1D77 ⊕ 0x4A904A90 = 0x86CE57E7
```

Body: `D7 07 E7 57 CE 86`  
Full frame (CRC `51 AD`):

```text
D3 91 10 03 57 00 00 06 D7 07 E7 57 CE 86 51 AD
```

### Alternate — “canonical” sequence `0x4A90`

Some tooling picks `sequence = (high + low + 0xBEEF) & 0xFFFF` when no sequence
is supplied. For the local seed that is `0x4A90`, which yields a **different**
response (`0x4C7E9D57`) and frame:

```text
D3 91 10 03 57 90 4A 06 D7 07 57 9D 7E 4C AC A1
```

Either frame works locally; do not mix sequence from one derivation with the
response from another.

---

## 7. Local proof

```bash
./run.sh
```

```text
gs> raw D3 91 10 03 57 00 00 06 D7 07 E7 57 CE 86 51 AD
[OBC] LTCP/1 OK SEQ=0000 CMD=D7 DATA=DIAGNOSTIC
[OBC] LOCAL_PROOF_OK
gs> status
[OBC] LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC
```

That completes the local objective. No event flag is printed on the local
socket.

---

## 8. Remote path (where the flag is)

The event service is a **TCP UART proxy**, not an HTTP verify API:

```bash
python3 groundstation.py console --host VERIFIER_HOST --port 43210
# or: nc VERIFIER_HOST 43210
```

Per TCP connection the verifier:

1. Allocates a session slot and starts a fresh QEMU.
2. Patches a **random** 32-bit mission seed into the ELF at VMA `0x00000400`
   (same symbol the banner and telemetry channel 0 read).
3. Bridges client ↔ firmware UART.
4. Inspects client **uplink** for a valid `0xD7` frame for
   that seed **and** a valid `GET_STATUS` (`0x10`) frame (APID, CRC, body, and
   session response checked independently of QEMU).
5. Watches firmware lines. Only after those uplink proofs, when it sees:

   ```text
   LTCP/1 OK SEQ=…. CMD=10 MODE=DIAGNOSTIC
   ```

   it injects:

   ```text
   FLAG <ctf_flag>
   ```

   on the same socket.

Implications:

- You must use the **session seed** from the banner (`SEED=XXXXXXXX`), not
  `C0DEC0DE`.
- `LOCAL_PROOF_OK` alone is **not** enough remotely.
- A forged/replayed status line without a correct uplink `0xD7` (+ status
  request) does not award the flag — the proxy does not trust UART alone.

The session response is a deterministic calculation using the public seed,
not a cryptographic authenticator.

---

## 9. End-to-end remote checklist

1. Connect TCP `:43210`.
2. Read the two boot lines; parse `SEED=` from the first.
3. Choose a sequence (e.g. `0x0000`) and compute
   `response = derive(seed, sequence)`.
4. Build and send the LTCP frame:

   ```text
   sync D3 91 | control 10 | APID 03 57 | seq LE | len 06
   | body D7 07 | response LE | CRC-16 BE
   ```

   The four response bytes after `D7 07` are mandatory.
5. Expect:

   ```text
   LTCP/1 OK … CMD=D7 DATA=DIAGNOSTIC
   LOCAL_PROOF_OK
   ```

6. Send the captured status frame:

   ```text
   D3 91 10 03 57 00 00 01 10 5B B3
   ```

7. Expect:

   ```text
   LTCP/1 OK … CMD=10 MODE=DIAGNOSTIC
   FLAG …
   ```

### Common failure modes

| Symptom | Likely cause |
|---------|----------------|
| `CODE=COMMAND` | Wrong opcode (e.g. still sending `0x42`) |
| `CODE=CRC` | Wrong poly/coverage/endian, or mutated header after CRC |
| `CODE=PAYLOAD` | Body length ≠ 6, missing id `07`, or wrong payload size |
| `CODE=SESSION` | Response not derived for this seed **and** sequence |
| `CODE=STATE` | OBC left in STANDBY; reset or `SET_MODE` back to SAFE |
| No `FLAG` after proof | Forgot `status` / `GET_STATUS` after entering diagnostic |

---

## 10. Automation

Organizer helper (`solve.py`, argparse + pwntools) — remote UART proxy only:

```bash
python3 organizer/solve.py --host VERIFIER_HOST --port 43210
```

Optional overrides: `--seed`, `--sequence`.
