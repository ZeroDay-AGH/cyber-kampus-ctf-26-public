OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(Reset_Handler)

DIAG_BASE = 0x00090000;
DIAG_SIZE = 0x00020000;
DIAG_SRAM_BASE = 0x20050000;
DIAG_SRAM_SIZE = 0x00010000;

MEMORY
{
    CODE (rx)  : ORIGIN = DIAG_BASE, LENGTH = DIAG_SIZE
    SRAM (rwx) : ORIGIN = DIAG_SRAM_BASE, LENGTH = DIAG_SRAM_SIZE
}

_stack_top = ORIGIN(SRAM) + LENGTH(SRAM);
_stack_limit = _stack_top - 8K;

SECTIONS
{
    .isr_vector ORIGIN(CODE) : ALIGN(4)
    {
        KEEP(*(.isr_vector))
    } > CODE

    .text : ALIGN(4)
    {
        *(.text.Reset_Handler)
        *(.text.Default_Handler)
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
    _code_load_end = LOADADDR(.data) + SIZEOF(.data);

    .bss (NOLOAD) : ALIGN(4)
    {
        _sbss = .;
        *(.bss*)
        *(COMMON)
        . = ALIGN(4);
        _ebss = .;
    } > SRAM
    _static_end = .;

    /DISCARD/ :
    {
        *(.note*)
        *(.eh_frame*)
        *(.ARM.exidx*)
        *(.ARM.extab*)
        *(.comment)
    }
}

ASSERT(ADDR(.isr_vector) == DIAG_BASE, "diagnostic vectors must start at DIAG_BASE")
ASSERT((_stack_top & 7) == 0, "initial MSP must be eight-byte aligned")
ASSERT(_code_load_end <= DIAG_BASE + DIAG_SIZE, "diagnostic exceeds DIAG_SIZE")
ASSERT(_static_end <= _stack_limit, "diagnostic SRAM overlaps stack")
