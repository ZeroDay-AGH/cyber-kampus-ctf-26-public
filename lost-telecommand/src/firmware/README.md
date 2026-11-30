# Challenge 01 firmware

This directory contains the P02B bare-metal OBC firmware for ARMv7-M. It uses
only a Cortex-M3 reset stub, a linker script, polling access to the
`mps2-an385` CMSDK APB UART0, and freestanding C. There is no CMSIS dependency,
vendor SDK, heap, interrupt-driven I/O, semihosting, host filesystem access, or
RTOS.

The reset vector starts at `0x00000000`, copies `.data`, clears `.bss`, and
enters `firmware_main`. The linker reserves the top 16 KiB of the 4 MiB SRAM
window for the descending stack and asserts the frozen 256 KiB loadable-code
and 64 KiB static-SRAM budgets. UART0 is used at `0x40004000` with divisor 217
and polled receive/transmit.

`ltcp.c` owns a 27-byte static stream buffer and the consumed-once framing
state machine. It performs length, control/version, CRC, and APID validation;
`mission.c` then applies command, payload, state, and session checks in frozen
precedence. CRC-16 and seed derivation are independent firmware C
implementations based on the written frozen specification. They do not import,
generate from, or link the P02A Python oracle.

The organizer ELF includes symbols/debug information and the three bounded
anti-AI inputs. The linker retains those inputs while merging them into
ordinary `.text`/`.rodata`. `obc.elf` is a `--strip-all` derivative of that
single organizer link with `.comment` removed. The no-anti-AI organizer-only
comparison link omits exactly those three source inputs.

Build prerequisites are CMake 3.18 or newer, Ninja, and the Arm GNU
`arm-none-eabi` toolchain. Running the firmware also requires
`qemu-system-arm` with the `mps2-an385` machine.

From the Challenge-1 directory:

```sh
make setup
make build
make host-test    # firmware/tests (host)
make qemu-test    # QEMU integration
```

QEMU integration tests use UART on `127.0.0.1:43210`; debug uses GDB on
`127.0.0.1:1234`.
