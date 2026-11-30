#ifndef KESTREL_DIAG_FLASH_H
#define KESTREL_DIAG_FLASH_H

#include "diag_objects.h"
#include "image_format.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef enum {
    DIAG_FLASH_OK = 0,
    DIAG_FLASH_ERR_ARG,
    DIAG_FLASH_ERR_LENGTH,
    DIAG_FLASH_ERR_POLICY,
    DIAG_FLASH_ERR_RANGE,
    DIAG_FLASH_ERR_META,
    DIAG_FLASH_ERR_BUSY,
    DIAG_FLASH_ERR_STATE
} diag_flash_status_t;

bool diag_meta_read(nor_meta_t *out);
uint32_t diag_active_bank(void);

/* True if [offset, offset+length) intersects Bank A/B (bootloader). */
bool diag_overlaps_bootloader(uint32_t offset, uint32_t length);

/* EEPROM read: absolute guest NOR; meta / banks / flight only (not QSPI). */
diag_flash_status_t diag_eeprom_read(
    uint32_t offset,
    uint8_t *out,
    size_t length
);

/*
 * Open validation: window check uses
 * `length > (FLIGHT_SIZE - offset)` (unsigned — wraps for large offsets).
 */
diag_flash_status_t diag_eeprom_validate_open(const eeprom_hdr_t *hdr);

/*
 * Destination resolve: base = FLIGHT_BASE + offset (uint32 wrap), then
 * policy (no Mask-ROM / diag / active bank).
 */
diag_flash_status_t diag_eeprom_resolve_dest(
    const eeprom_hdr_t *hdr,
    uint32_t *base_out,
    uint32_t *cap_out
);

diag_flash_status_t diag_nor_write(
    uint32_t base,
    uint32_t offset,
    const uint8_t *data,
    size_t length,
    uint32_t cap
);

void diag_system_reset(void);

#ifdef DIAG_TESTING
void diag_test_nor_reset(void);
uint8_t *diag_test_nor(void);
size_t diag_test_nor_size(void);
bool diag_test_reboot_requested(void);
void diag_test_clear_reboot(void);
#else
void diag_system_reset(void) __attribute__((noreturn));
#endif

#endif
