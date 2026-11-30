OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(recovery_entry)

BL_LOAD_BASE = 0x20004000;
BL_LOAD_MAX  = 0x00040000; /* 256 KiB — must match nor_map.h BANK_SIZE / BL_LOAD_MAX */

MEMORY
{
    BL (rwx) : ORIGIN = BL_LOAD_BASE, LENGTH = BL_LOAD_MAX
}

SECTIONS
{
    .text ORIGIN(BL) : ALIGN(4)
    {
        _text_crc_start = .;
        KEEP(*(.text.recovery_entry))
        *(.text*)
        _text_crc_end = .;
    } > BL

    .rodata : ALIGN(4)
    {
        *(.rodata*)
        KEEP(*(.rodata.embedded_pubkey))
        . = ALIGN(4);
    } > BL

    .data : ALIGN(4)
    {
        _sdata = .;
        *(.data*)
        . = ALIGN(4);
        _edata = .;
    } > BL
    _sidata = ADDR(.data);

    .bss (NOLOAD) : ALIGN(4)
    {
        _sbss = .;
        *(.bss*)
        *(COMMON)
        . = ALIGN(4);
        _ebss = .;
    } > BL

    /DISCARD/ : { *(.note*) *(.eh_frame*) *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.isr_vector*) }
}

ASSERT(ADDR(.text) == BL_LOAD_BASE, "recovery payload must start at BL_LOAD_BASE")
