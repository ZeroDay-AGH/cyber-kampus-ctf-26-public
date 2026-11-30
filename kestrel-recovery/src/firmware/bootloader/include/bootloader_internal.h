#ifndef KESTREL_BOOTLOADER_INTERNAL_H
#define KESTREL_BOOTLOADER_INTERNAL_H

#include "image_format.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef enum {
    BL_OK = 0,
    BL_ERR_HW = 1,
    BL_ERR_SELFTEST = 2,
    BL_ERR_POLICY = 3,
    BL_ERR_HEADER = 4,
    BL_ERR_FIT = 5,
    BL_ERR_KEYRING = 6,
    BL_ERR_SIGNATURE = 7,
    BL_ERR_ENTRY = 8
} bl_status_t;

typedef struct {
    uint32_t epoch;
    uint32_t flags;
    uint32_t usage_count;
    const uint8_t *pubkey;
} key_slot_t;

#define KEY_FLAG_DEPRECATED   0x0001u
#define KEY_FLAG_DEVELOPMENT  0x0002u
#define KEY_FLAG_PRODUCTION   0x0004u
#define KEY_FLAG_RECOVERY     0x0008u
#define KEY_FLAG_LOCKED       0x0100u

typedef struct {
    uint32_t mission_phase;
    uint32_t min_image_gen;
    uint32_t allow_legacy_fit;
    uint32_t require_production_key;
    uint32_t watchdog_pet_interval;
} boot_policy_t;

void recovery_hw_bringup(void);
bool recovery_qspi_available(void);
bool recovery_selftest(void);
void recovery_policy_load(boot_policy_t *policy);
bl_status_t recovery_policy_check(const boot_policy_t *policy, const flight_header_t *hdr);

bl_status_t recovery_fit_probe(
    const uint8_t *payload,
    uint32_t payload_size,
    uint32_t *out_flags,
    const char **out_format
);
bl_status_t recovery_keyring_resolve(
    const boot_policy_t *policy,
    const flight_header_t *hdr,
    const uint8_t **out_pubkey
);
bl_status_t recovery_verify_image(
    const flight_header_t *hdr,
    const uint8_t *payload,
    const uint8_t *pubkey
);

void recovery_report_fail(bl_status_t status);
void recovery_boot_diagnostic(void) __attribute__((noreturn));
void recovery_enter_recovery_mode(void) __attribute__((noreturn));
void recovery_boot_flight(const flight_header_t *hdr) __attribute__((noreturn));

#endif
