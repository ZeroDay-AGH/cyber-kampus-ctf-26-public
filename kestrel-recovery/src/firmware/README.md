# Challenge-2 firmware

Bare-metal images for ARMv7-M (Cortex-M3 / `mps2-an385`). Freestanding C,
CMSDK UART0 — no CMSIS, heap, RTOS, or semihosting.

## Layout

| Path | Role |
|------|------|
| `maskrom/src/` | Immutable bootstrap sources |
| `bootloader/src/` + `bootloader/include/` | Stage-1 recovery bootloader |
| `diag/src/` + `diag/include/` | Diagnostic maintenance FSW |
| `flight_test/src/` | Organizer signed bare-metal flight smoke ELF |
| `common/src/` + `common/include/` | Shared UART / print / CRC / NOR headers |
| `third_party/monocypher/` | Ed25519 for the bootloader |
| `tests/` | Host-side diagnostic unit tests |

Each image keeps its linker script at `<image>/linker.ld`.

Organizer build:

```sh
make setup
make build
make host-test
make runtime-image
```

Participants interact with the remote diagnostic console only.
