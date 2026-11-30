#include "boot_jump.h"
#include "image_format.h"
#include "nor_map.h"
#include "print.h"
#include "bootloader_internal.h"

#include <stdint.h>

static const char *status_name(bl_status_t status)
{
    switch (status) {
    case BL_OK:
        return "OK";
    case BL_ERR_HW:
        return "HW";
    case BL_ERR_SELFTEST:
        return "SELFTEST";
    case BL_ERR_POLICY:
        return "POLICY";
    case BL_ERR_HEADER:
        return "HEADER";
    case BL_ERR_FIT:
        return "FIT";
    case BL_ERR_KEYRING:
        return "KEYRING";
    case BL_ERR_SIGNATURE:
        return "SIGNATURE";
    case BL_ERR_ENTRY:
        return "ENTRY";
    default:
        return "UNKNOWN";
    }
}

/* K3BOOT/1 FAIL STAGE=BOOTLOADER CODE=<name> */
void recovery_report_fail(bl_status_t status)
{
    print_fail_code(PROTO_BOOT, "BOOTLOADER", status_name(status));
}

/* Fail-soft → diagnostic firmware vector table. */
void recovery_boot_diagnostic(void)
{
    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("ACTION", "DIAGNOSTIC");
    print_end();
    boot_vector_table(DIAG_BASE);
}

/* After exhausted flight boot retries: announce recovery mode, then diag. */
void recovery_enter_recovery_mode(void)
{
    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("MODE", "RECOVERY");
    print_field("REASON", "BOOT_LOOP");
    print_field_u32("ATTEMPTS", 3u);
    print_end();
    recovery_boot_diagnostic();
}

/* Verified flight image → jump to its Cortex-M vector base. */
void recovery_boot_flight(const flight_header_t *hdr)
{
    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("CHECK", "SIGNATURE");
    print_field("ALG", "ED25519");
    print_field("DATA", "OK");
    print_field_u32("PSIZE", hdr->payload_size);
    print_end();

    if (hdr->entry == 0u
        || hdr->entry < FLIGHT_BASE
        || hdr->entry >= (FLIGHT_BASE + FLIGHT_SIZE)) {
        recovery_report_fail(BL_ERR_ENTRY);
        for (;;) {
        }
    }

    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("ACTION", "FLIGHT");
    print_field_hex32("ENTRY", hdr->entry);
    print_field_u32("PSIZE", hdr->payload_size);
    print_end();

    boot_vector_table(hdr->entry);
}
