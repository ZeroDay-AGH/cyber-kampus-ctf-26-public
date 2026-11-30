#ifndef KESTREL_BOOT_JUMP_H
#define KESTREL_BOOT_JUMP_H

#include <stdint.h>

/* Transfer control to a Cortex-M image with vector table at `base`. */
static inline void boot_vector_table(uint32_t base) __attribute__((noreturn));
static inline void boot_vector_table(uint32_t base)
{
    const uint32_t *vectors = (const uint32_t *)(uintptr_t)base;
    const uint32_t sp = vectors[0];
    const uint32_t reset = vectors[1];
    volatile uint32_t *vtor = (volatile uint32_t *)(uintptr_t)0xE000ED08u;

    /* Relocate vectors so IRQs (e.g. UART0 RX / WFI) hit the new image. */
    *vtor = base & ~0x7Fu;

    __asm__ volatile(
        "msr msp, %0\n"
        "dsb\n"
        "isb\n"
        "bx %1\n"
        :
        : "r"(sp), "r"(reset)
        : "memory"
    );

    for (;;) {
    }
}

/* Jump to a Thumb function linked to run from `entry` (SRAM BL payload). */
static inline void jump_thumb(uint32_t entry) __attribute__((noreturn));
static inline void jump_thumb(uint32_t entry)
{
    const uint32_t thumb = entry | 1u;
    __asm__ volatile(
        "dsb\n"
        "isb\n"
        "bx %0\n"
        :
        : "r"(thumb)
        : "memory"
    );
    for (;;) {
    }
}

#endif
