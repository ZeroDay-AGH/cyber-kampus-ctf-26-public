#include "boot_jump.h"
#include "crc32.h"
#include "image_format.h"
#include "nor_map.h"
#include "print.h"
#include "uart.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

static void memcpy_u8(uint8_t *dst, const uint8_t *src, uint32_t length)
{
    for (uint32_t i = 0u; i < length; ++i) {
        dst[i] = src[i];
    }
}

/* Bank-select metadata: magic + active bank in range. */
static bool meta_valid(const nor_meta_t *meta)
{
    if (meta->magic != K3_MAGIC_MD) {
        return false;
    }
    if (meta->active_bank > 1u) {
        return false;
    }
    return true;
}

/*
 * Recovery-bank image: K3BL header + payload. CRC covers header(with crc=0)
 * concatenated with payload. Never performs signature crypto here.
 */
static bool bank_valid(const bl_header_t *hdr, uint32_t bank_base)
{
    if (hdr->magic != K3_MAGIC_BL) {
        return false;
    }
    if (hdr->length < BL_HEADER_SIZE || hdr->length > BANK_SIZE) {
        return false;
    }
    if ((hdr->length - BL_HEADER_SIZE) > BL_LOAD_MAX) {
        return false;
    }
    if (hdr->entry != 0u) {
        return false;
    }

    bl_header_t tmp = *hdr;
    tmp.crc32 = 0u;
    uint32_t crc = crc32_ieee_update(crc32_ieee_init(), &tmp, BL_HEADER_SIZE);
    const uint8_t *payload =
        (const uint8_t *)(uintptr_t)(bank_base + BL_HEADER_SIZE);
    crc = crc32_ieee_update(crc, payload, hdr->length - BL_HEADER_SIZE);
    return crc32_ieee_final(crc) == hdr->crc32;
}

/* Fail-soft: bad meta/bank → boot diagnostic vector table. */
static void boot_diagnostic(const char *code) __attribute__((noreturn));
static void boot_diagnostic(const char *code)
{
    print_fail_code(PROTO_BOOT, "MASKROM", code);
    print_ok(PROTO_BOOT);
    print_field("STAGE", "MASKROM");
    print_field("ACTION", "DIAGNOSTIC");
    print_end();
    boot_vector_table(DIAG_BASE);
}

void maskrom_main(void) __attribute__((noreturn));

void maskrom_main(void)
{
    uart_init();

    print_ok(PROTO_BOOT);
    print_field("STAGE", "MASKROM");
    print_field("FSW", "MASK-ROM");
    print_end();

    const nor_meta_t *meta = (const nor_meta_t *)(uintptr_t)META_BASE;
    if (!meta_valid(meta)) {
        boot_diagnostic("META");
    }

    const uint32_t bank_base =
        (meta->active_bank == 0u) ? BANK_A_BASE : BANK_B_BASE;
    const char *bank_name = (meta->active_bank == 0u) ? "A" : "B";
    const uint32_t generation =
        (meta->active_bank == 0u) ? meta->generation_a : meta->generation_b;

    print_ok(PROTO_BOOT);
    print_field("STAGE", "MASKROM");
    print_field("CHECK", "META");
    print_field("ACTIVE", bank_name);
    print_field_hex32("GEN_A", meta->generation_a);
    print_field_hex32("GEN_B", meta->generation_b);
    print_end();

    const bl_header_t *hdr = (const bl_header_t *)(uintptr_t)bank_base;
    if (!bank_valid(hdr, bank_base)) {
        boot_diagnostic("BOOTLOADER");
    }

    const uint32_t payload_len = hdr->length - BL_HEADER_SIZE;

    print_ok(PROTO_BOOT);
    print_field("STAGE", "MASKROM");
    print_field("CHECK", "BOOTLOADER");
    print_field("BL", bank_name);
    print_field_hex32("BL_BASE", bank_base);
    print_field_hex32("GEN", generation);
    print_field("ALG", "CRC32");
    print_field_hex32("CRC", hdr->crc32);
    print_field_u32("LEN", hdr->length);
    print_field_hex32("LOAD", BL_LOAD_BASE);
    print_field_u32("SIZE", payload_len);
    print_end();

    print_ok(PROTO_BOOT);
    print_field("STAGE", "MASKROM");
    print_field("CHECK", "LAYOUT");
    print_field("DATA", "META@4000,A@10000,B@50000,FLIGHT@B0000");
    print_end();

    print_ok(PROTO_BOOT);
    print_field("STAGE", "MASKROM");
    print_field("NEXT", "BOOTLOADER");
    print_end();

    /* Copy recovery payload into SRAM and transfer control (Thumb). */
    const uint8_t *payload =
        (const uint8_t *)(uintptr_t)(bank_base + BL_HEADER_SIZE);
    uint8_t *dest = (uint8_t *)(uintptr_t)BL_LOAD_BASE;
    memcpy_u8(dest, payload, payload_len);

    jump_thumb(BL_LOAD_BASE);
}
