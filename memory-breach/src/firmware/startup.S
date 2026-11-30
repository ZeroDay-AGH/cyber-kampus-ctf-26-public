/* AERO-03 — startup Cortex-M3 (QEMU mps2-an385).
 *
 * - tablica wektorów od adresu 0x00000000 (kod),
 * - początkowy wskaźnik stosu = szczyt RAM (0x20000000 + 4 MiB),
 * - Reset_Handler: kopiowanie .data do RAM, zerowanie .bss, wywołanie main,
 * - HardFault_Handler = pętla (urzadzenie milczy, nie craszuje QEMU).
 */
.syntax unified
.cpu cortex-m3
.thumb

.section .isr_vector, "a", %progbits
.global _vectors
_vectors:
    .word 0x20400000          /* 0:  poczatkowy SP (szczyt RAM) */
    .word Reset_Handler       /* 1:  Reset */
    .word NMI_Handler         /* 2:  NMI */
    .word HardFault_Handler   /* 3:  HardFault */
    .word Default_Handler     /* 4:  MemManage */
    .word Default_Handler     /* 5:  BusFault */
    .word Default_Handler     /* 6:  UsageFault */
    .word 0                    /* 7:  reserved */
    .word 0                    /* 8:  reserved */
    .word 0                    /* 9:  reserved */
    .word 0                    /* 10: reserved */
    .word Default_Handler     /* 11: SVCall */
    .word Default_Handler     /* 12: DebugMonitor */
    .word 0                    /* 13: reserved */
    .word Default_Handler     /* 14: PendSV */
    .word Default_Handler     /* 15: SysTick */

.section .text.Reset_Handler, "ax", %progbits
.thumb_func
.global Reset_Handler
Reset_Handler:
    /* kopiowanie .data z CODE (LMA) do RAM (VMA) */
    ldr     r0, =_sidata
    ldr     r1, =_sdata
    ldr     r2, =_edata
1:
    cmp     r1, r2
    bcs     2f
    ldr     r3, [r0], #4
    str     r3, [r1], #4
    b       1b
2:
    /* zerowanie .bss */
    ldr     r1, =_sbss
    ldr     r2, =_ebss
3:
    cmp     r1, r2
    bcs     4f
    movs    r3, #0
    str     r3, [r1], #4
    b       3b
4:
    bl      main
    /* main nie powinno wracac; jesli wraca — wisimy */
hang:
    b       hang

.section .text.handlers, "ax", %progbits
.thumb_func
.global Default_Handler
Default_Handler:
    b       .

.thumb_func
.global HardFault_Handler
HardFault_Handler:
    b       .

.thumb_func
.global NMI_Handler
NMI_Handler:
    b       .
