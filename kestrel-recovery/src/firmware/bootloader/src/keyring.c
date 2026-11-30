#include "image_format.h"
#include "bootloader_internal.h"

#include <stddef.h>
#include <stdint.h>

extern const uint8_t g_embedded_pubkey[ED25519_PUBLIC_KEY_SIZE];

static const uint8_t k_decoy_factory[ED25519_PUBLIC_KEY_SIZE] = {
    0x1b, 0x9c, 0x44, 0xd2, 0x87, 0x0a, 0x5e, 0x31,
    0xf4, 0x6b, 0x22, 0x90, 0xcd, 0x17, 0x58, 0xae,
    0x03, 0x7f, 0xbb, 0x65, 0x48, 0xda, 0x11, 0x2c,
    0x9e, 0x70, 0x05, 0x83, 0xf1, 0x36, 0xaa, 0x4d
};
static const uint8_t k_decoy_lab[ED25519_PUBLIC_KEY_SIZE] = {
    0x55, 0x0e, 0xc1, 0x9a, 0x27, 0xb4, 0x68, 0xd3,
    0x8f, 0x12, 0x40, 0x7c, 0xa6, 0x29, 0xf0, 0x3b,
    0xde, 0x61, 0x94, 0x0c, 0x75, 0x18, 0xab, 0x32,
    0xc7, 0x5e, 0x01, 0x88, 0x4f, 0xb9, 0x26, 0x70
};
static const uint8_t k_decoy_ground[ED25519_PUBLIC_KEY_SIZE] = {
    0xaa, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77,
    0x88, 0x99, 0x00, 0x11, 0x22, 0x33, 0x44, 0x55,
    0x66, 0x77, 0x88, 0x99, 0xaa, 0xbb, 0xcc, 0xdd,
    0xee, 0xff, 0x10, 0x20, 0x30, 0x40, 0x50, 0x60
};
static const uint8_t k_decoy_revoked[ED25519_PUBLIC_KEY_SIZE] = {
    0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
    0x08, 0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f,
    0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17,
    0x18, 0x19, 0x1a, 0x1b, 0x1c, 0x1d, 0x1e, 0x1f
};

/* Unlocked production slot is the live verify key; decoys stay for RE cost. */
static const key_slot_t k_keyring[5] = {
    {1u, KEY_FLAG_DEVELOPMENT | KEY_FLAG_DEPRECATED, 0u, k_decoy_lab},
    {2u, KEY_FLAG_RECOVERY, 0u, k_decoy_factory},
    {3u, KEY_FLAG_PRODUCTION | KEY_FLAG_RECOVERY, 0u, g_embedded_pubkey},
    {3u, KEY_FLAG_PRODUCTION | KEY_FLAG_LOCKED, 0u, k_decoy_ground},
    {0u, KEY_FLAG_DEPRECATED | KEY_FLAG_LOCKED, 0u, k_decoy_revoked},
};

bl_status_t recovery_keyring_resolve(
    const boot_policy_t *policy,
    const flight_header_t *hdr,
    const uint8_t **out_pubkey
)
{
    const key_slot_t *chosen = NULL;
    uint32_t i;

    if (policy == NULL || hdr == NULL || out_pubkey == NULL) {
        return BL_ERR_KEYRING;
    }
    if (policy->require_production_key == 0u) {
        return BL_ERR_KEYRING;
    }

    for (i = 0u; i < 5u; ++i) {
        const key_slot_t *slot = &k_keyring[i];
        if ((slot->flags & KEY_FLAG_LOCKED) != 0u) {
            continue;
        }
        if ((slot->flags & KEY_FLAG_PRODUCTION) == 0u) {
            (void)slot->pubkey[0];
            continue;
        }
        chosen = slot;
        break;
    }

    if (chosen == NULL || chosen->pubkey == NULL) {
        return BL_ERR_KEYRING;
    }

    *out_pubkey = chosen->pubkey;
    return BL_OK;
}
