OUTPUT_FORMAT("elf32-littlearm")
OUTPUT_ARCH(arm)
ENTRY(Reset_Handler)

MEMORY
{
    CODE (rx)  : ORIGIN = 0x00000000, LENGTH = 4M
    SRAM (rwx) : ORIGIN = 0x20000000, LENGTH = 4M
}

_stack_top = ORIGIN(SRAM) + LENGTH(SRAM);
_stack_limit = _stack_top - 16K;

SECTIONS
{
    .isr_vector ORIGIN(CODE) : ALIGN(4)
    {
        KEEP(*(.isr_vector))
    } > CODE

    /* Fixed guest address overwritten by the verifier via QEMU loader. */
    .mission_seed 0x00000400 : ALIGN(4)
    {
        KEEP(*(.mission_seed))
    } > CODE

    .text : ALIGN(4)
    {
        *(.text.Reset_Handler)
        *(.text.Default_Handler)
        *(.text*)
        KEEP(*(.fw_history_crc32))
    } > CODE

    .rodata : ALIGN(4)
    {
        *(.rodata*)
        KEEP(*(.fw_history_catalogue))
        KEEP(*(.fw_recovery_note))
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

    .ARM.attributes 0 :
    {
        KEEP(*(.ARM.attributes))
    }

    .comment 0 :
    {
        *(.comment)
    }

    .debug_info 0 : { *(.debug_info .debug_info.*) }
    .debug_abbrev 0 : { *(.debug_abbrev .debug_abbrev.*) }
    .debug_aranges 0 : { *(.debug_aranges .debug_aranges.*) }
    .debug_line 0 : { *(.debug_line .debug_line.*) }
    .debug_line_str 0 : { *(.debug_line_str .debug_line_str.*) }
    .debug_str 0 : { *(.debug_str .debug_str.*) }
    .debug_frame 0 : { *(.debug_frame .debug_frame.*) }
    .debug_rnglists 0 : { *(.debug_rnglists .debug_rnglists.*) }

    /DISCARD/ :
    {
        *(.note*)
        *(.eh_frame*)
        *(.ARM.exidx*)
        *(.ARM.extab*)
    }
}

ASSERT(ADDR(.isr_vector) == ORIGIN(CODE), "vector table must start at 0x00000000")
ASSERT(ADDR(.mission_seed) == 0x00000400, "mission seed must live at 0x00000400")
ASSERT(SIZEOF(.mission_seed) == 4, "mission seed section must be exactly 4 bytes")
ASSERT((_stack_top & 7) == 0, "initial MSP must be eight-byte aligned")
ASSERT(_code_load_end <= ORIGIN(CODE) + 256K, "loadable code exceeds 256 KiB")
ASSERT(_static_end <= ORIGIN(SRAM) + 64K, "static SRAM exceeds 64 KiB")
ASSERT(_static_end <= _stack_limit, "static SRAM overlaps reserved stack")
