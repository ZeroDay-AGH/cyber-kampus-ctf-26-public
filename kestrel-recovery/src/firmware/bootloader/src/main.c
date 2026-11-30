#include "image_format.h"
#include "nor_map.h"
#include "print.h"
#include "bootloader_internal.h"
#include "uart.h"

#include <stdint.h>

void recovery_main(void) __attribute__((noreturn));

/*
 * Recovery bootloader entry (runs from SRAM after Mask-ROM copy).
 * Emits Challenge-1-style status lines: K3BOOT/1 OK|FAIL STAGE=BOOTLOADER ...
 */
void recovery_main(void)
{
    /* Clear BSS in the SRAM payload window. */
    extern uint32_t _sbss[];
    extern uint32_t _ebss[];
    for (uint32_t *p = _sbss; p < _ebss; ++p) {
        *p = 0u;
    }

    uart_init();

    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("FSW", "3.8");
    print_field("SLOT", "FLIGHT");
    print_field_hex32("FLIGHT", FLIGHT_BASE);
    print_end();

    /* Hardware bring-up (clock / watchdog / NOR stubs). */
    recovery_hw_bringup();
    print_ok_check(PROTO_BOOT, "BOOTLOADER", "BRINGUP");
    if (recovery_qspi_available()) {
        print_ok_check(PROTO_BOOT, "BOOTLOADER", "QSPI");
    } else {
        print_fail_code(PROTO_BOOT, "BOOTLOADER", "QSPI");
    }

    if (!recovery_selftest()) {
        recovery_report_fail(BL_ERR_SELFTEST);
        recovery_boot_diagnostic();
    }
    print_ok_check(PROTO_BOOT, "BOOTLOADER", "SELFTEST");

    boot_policy_t policy;
    recovery_policy_load(&policy);
    print_ok_check_data(PROTO_BOOT, "BOOTLOADER", "POLICY", "POST_ANOMALY");

    /* Flight-image slot header (K3FL) — junk image fails later at signature. */
    const flight_header_t *hdr =
        (const flight_header_t *)(uintptr_t)FLIGHT_BASE;
    if (hdr->magic != K3_MAGIC_FL || hdr->header_size != FLIGHT_HEADER_SIZE
        || hdr->payload_size > (FLIGHT_SIZE - FLIGHT_HEADER_SIZE)) {
        recovery_report_fail(BL_ERR_HEADER);
        recovery_boot_diagnostic();
    }
    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("CHECK", "HEADER");
    print_field("DATA", "FLIGHT");
    print_field("MAGIC", "K3FL");
    print_field_u32("HSIZE", hdr->header_size);
    print_field_u32("PSIZE", hdr->payload_size);
    print_field_hex32("ENTRY", hdr->entry);
    print_end();

    bl_status_t st = recovery_policy_check(&policy, hdr);
    if (st != BL_OK) {
        recovery_report_fail(st);
        recovery_boot_diagnostic();
    }

    const uint8_t *payload =
        (const uint8_t *)(uintptr_t)(FLIGHT_BASE + FLIGHT_HEADER_SIZE);
    uint32_t fit_flags = 0u;
    const char *format = "RAW";
    st = recovery_fit_probe(payload, hdr->payload_size, &fit_flags, &format);
    if (st != BL_OK) {
        recovery_report_fail(st);
        recovery_boot_diagnostic();
    }
    (void)fit_flags;
    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("CHECK", "FORMAT");
    print_field("DATA", format);
    print_field_u32("PSIZE", hdr->payload_size);
    print_end();

    /* Keyring selects the production pubkey (decoys exist for RE cost). */
    const uint8_t *pubkey = NULL;
    st = recovery_keyring_resolve(&policy, hdr, &pubkey);
    if (st != BL_OK || pubkey == NULL) {
        recovery_report_fail(st);
        recovery_boot_diagnostic();
    }
    print_ok(PROTO_BOOT);
    print_field("STAGE", "BOOTLOADER");
    print_field("CHECK", "KEYRING");
    print_field("DATA", "PRODUCTION");
    print_field("ALG", "ED25519");
    uart_write(" PK=");
    for (uint32_t i = 0u; i < ED25519_PUBLIC_KEY_SIZE; ++i) {
        print_hex8(pubkey[i]);
    }
    print_end();

    /*
     * Real Ed25519 verify over the flight-slot payload (Monocypher).
     * Default NOR packs a junk K3FL image with an invalid signature so this
     * path fails; intended player path is pubkey/image replace, not a nop.
     * Retry up to three times (soft boot loop), then enter recovery → diag.
     */
    enum { FLIGHT_BOOT_ATTEMPTS = 3u };
    for (uint32_t attempt = 1u; attempt <= (uint32_t)FLIGHT_BOOT_ATTEMPTS; ++attempt) {
        print_ok(PROTO_BOOT);
        print_field("STAGE", "BOOTLOADER");
        print_field("CHECK", "SIGNATURE");
        print_field("ALG", "ED25519");
        print_field_u32("PSIZE", hdr->payload_size);
        print_field_u32("ATTEMPT", attempt);
        print_field_u32("MAX", (uint32_t)FLIGHT_BOOT_ATTEMPTS);
        print_end();

        st = recovery_verify_image(hdr, payload, pubkey);
        if (st == BL_OK) {
            recovery_boot_flight(hdr);
        }

        recovery_report_fail(st);
        if (attempt < (uint32_t)FLIGHT_BOOT_ATTEMPTS) {
            print_ok(PROTO_BOOT);
            print_field("STAGE", "BOOTLOADER");
            print_field("ACTION", "RETRY");
            print_field_u32("ATTEMPT", attempt);
            print_field_u32("MAX", (uint32_t)FLIGHT_BOOT_ATTEMPTS);
            print_end();
        }
    }

    recovery_enter_recovery_mode();
}

/* First instruction of the bank payload — Mask-ROM jumps here after copy. */
void recovery_entry(void) __attribute__((section(".text.recovery_entry"), naked, used, noreturn));
void recovery_entry(void)
{
    __asm__ volatile("b recovery_main\n");
}
