OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(Reset_Handler)

MASKROM_BASE = 0x00000000;
MASKROM_SIZE = 0x00004000;

MEMORY
{
    CODE (rx)  : ORIGIN = MASKROM_BASE, LENGTH = MASKROM_SIZE
    SRAM (rwx) : ORIGIN = 0x20000000, LENGTH = 16K
}

_stack_top = ORIGIN(SRAM) + LENGTH(SRAM);

SECTIONS
{
    .isr_vector ORIGIN(CODE) : ALIGN(4)
    {
        KEEP(*(.isr_vector))
    } > CODE

    .text : ALIGN(4)
    {
        *(.text.Reset_Handler)
        *(.text*)
    } > CODE

    .rodata : ALIGN(4)
    {
        *(.rodata*)
        . = ALIGN(4);
    } > CODE

    .data : ALIGN(4)
    {
        _sdata = .;
        *(.data*)
        . = ALIGN(4);
        _edata = .;
    } > SRAM AT > CODE
    _sidata = LOADADDR(.data);

    .bss (NOLOAD) : ALIGN(4)
    {
        _sbss = .;
        *(.bss*)
        *(COMMON)
        . = ALIGN(4);
        _ebss = .;
    } > SRAM

    /DISCARD/ : { *(.note*) *(.eh_frame*) *(.ARM.exidx*) *(.ARM.extab*) *(.comment) }
}

ASSERT(ADDR(.isr_vector) == MASKROM_BASE, "mask-rom vectors must be at MASKROM_BASE")
ASSERT((_stack_top & 7) == 0, "MSP alignment")
