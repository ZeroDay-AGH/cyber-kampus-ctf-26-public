OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(Reset_Handler)

/* Payload is placed immediately after the K3FL header in the flight slot. */
FLIGHT_HEADER_SIZE = 80;
FLIGHT_PAYLOAD_BASE = 0x000B0000 + FLIGHT_HEADER_SIZE; /* 0x000B0050 */
FLIGHT_PAYLOAD_MAX  = 0x00080000 - FLIGHT_HEADER_SIZE;

FLIGHT_SRAM_BASE = 0x20060000;
FLIGHT_SRAM_SIZE = 0x00010000;

MEMORY
{
    CODE (rx)  : ORIGIN = FLIGHT_PAYLOAD_BASE, LENGTH = FLIGHT_PAYLOAD_MAX
    SRAM (rwx) : ORIGIN = FLIGHT_SRAM_BASE, LENGTH = FLIGHT_SRAM_SIZE
}

_stack_top = ORIGIN(SRAM) + LENGTH(SRAM);
_stack_limit = _stack_top - 4K;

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

ASSERT(ADDR(.isr_vector) == FLIGHT_PAYLOAD_BASE, "flight vectors must follow K3FL header")
ASSERT((_stack_top & 7) == 0, "initial MSP must be eight-byte aligned")
ASSERT(_code_load_end <= FLIGHT_PAYLOAD_BASE + FLIGHT_PAYLOAD_MAX, "flight payload too large")
ASSERT(_static_end <= _stack_limit, "flight SRAM overlaps stack")
