#include "crc32.h"
#include "nor_map.h"
#include "bootloader_internal.h"

#include <stddef.h>
#include <stdint.h>

static const uint8_t k_policy_blob[64] = {
    0x3c, 0x91, 0x0a, 0x55, 0xe2, 0x17, 0x8b, 0x44,
    0x60, 0xde, 0xad, 0xbe, 0xef, 0x01, 0x38, 0x7a,
    0x12, 0x34, 0x56, 0x78, 0x9a, 0xbc, 0xde, 0xf0,
    0x0f, 0x1e, 0x2d, 0x3c, 0x4b, 0x5a, 0x69, 0x78,
    0xa7, 0xb6, 0xc5, 0xd4, 0xe3, 0xf2, 0x01, 0x10,
    0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99,
    0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff, 0x10, 0x20,
    0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90, 0xa0
};

static uint32_t policy_mix(uint32_t seed)
{
    uint32_t acc = seed ^ 0xA53C91E2u;
    for (uint32_t i = 0u; i < 64u; ++i) {
        acc = (acc * 1664525u) + 1013904223u + k_policy_blob[i];
        acc ^= (uint32_t)k_policy_blob[(acc >> 8u) & 63u] << (i & 7u);
    }
    return acc;
}

void recovery_policy_load(boot_policy_t *policy)
{
    const nor_meta_t *meta = (const nor_meta_t *)(uintptr_t)META_BASE;
    const uint32_t mix = policy_mix(meta->generation_a ^ meta->generation_b);

    policy->mission_phase = 0x04u;
    policy->min_image_gen = 0u;
    policy->allow_legacy_fit = 1u;
    policy->require_production_key = 1u;
    policy->watchdog_pet_interval = 0x40u + (mix & 0x1Fu);
    (void)mix;
}

bl_status_t recovery_policy_check(const boot_policy_t *policy, const flight_header_t *hdr)
{
    if (policy->mission_phase != 0x04u) {
        return BL_ERR_POLICY;
    }
    if (policy->require_production_key == 0u) {
        return BL_ERR_POLICY;
    }
    if (hdr->payload_size == 0u) {
        return BL_ERR_POLICY;
    }
    if (hdr->payload_size > (FLIGHT_SIZE - FLIGHT_HEADER_SIZE)) {
        return BL_ERR_POLICY;
    }
    if (policy->min_image_gen > 0xFFFFu) {
        return BL_ERR_POLICY;
    }
    return BL_OK;
}
