/* AERO-03 — platforma docelowa: QEMU mps2-an385 (ARM Cortex-M3).
 *
 * Mapa pamięci AN385 (wg implementacji QEMU):
 *   - obszar wykonywalny: 0x00000000 (SRAM1, 4 MiB),
 *   - RAM:               0x20000000 (SRAM,   4 MiB),
 *   - UART0 (CMSDK UART): 0x40004000 (kanal uczestnika),
 *   - UART1 (CMSDK UART): 0x40005000 (kanal supervisorowy, tylko TX).
 */
#ifndef AERO_PLATFORM_H
#define AERO_PLATFORM_H

#include <stdint.h>
#include <stddef.h>

#define AERO_CODE_BASE  0x00000000UL
#define AERO_RAM_BASE   0x20000000UL
#define AERO_RAM_SIZE   (4UL * 1024UL * 1024UL)
#define AERO_STACK_TOP  (AERO_RAM_BASE + AERO_RAM_SIZE)

/* Dostęp do rejestru 32-bit MMIO. */
#define AERO_MMIO32(addr) (*(volatile uint32_t *)(uintptr_t)(addr))

#endif /* AERO_PLATFORM_H */
