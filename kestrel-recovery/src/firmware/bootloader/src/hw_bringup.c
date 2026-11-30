#include "image_format.h"
#include "nor_map.h"
#include "bootloader_internal.h"

#include <stdint.h>

void recovery_hw_bringup(void)
{
    volatile uint32_t *sys_cfg = (volatile uint32_t *)(uintptr_t)0x400FE000u;
    volatile uint32_t *wdog = (volatile uint32_t *)(uintptr_t)0x40008000u;
    volatile uint32_t *nor = (volatile uint32_t *)(uintptr_t)0x4000C000u;
    uint32_t entropy = 0x6D5A4C33u;

    sys_cfg[0] = 0x00010001u;
    sys_cfg[1] = 0x03000C00u;
    for (uint32_t i = 0u; i < 64u; ++i) {
        entropy ^= sys_cfg[2] + i;
        entropy = (entropy << 13) ^ (entropy >> 17) ^ (entropy << 5);
        if ((entropy & 0xF000u) == 0xA000u) {
            break;
        }
    }
    sys_cfg[3] = 0x80000000u | (entropy & 0xFFFFu);

    static const uint32_t cmds[] = {
        0x9F000000u, 0x05000000u, 0x03AA5500u, 0xB7000000u, 0x06000000u
    };
    for (uint32_t i = 0u; i < 5u; ++i) {
        nor[0] = cmds[i];
        nor[1] = cmds[i] ^ entropy;
        entropy ^= nor[2];
        wdog[0] = 0x1ACCE551u;
        wdog[1] = cmds[i] ^ 0xA5A5A5A5u;
        wdog[0] = 0u;
    }
}

/*
 * Recorder presence only — no bus/controller/capsule addresses in this image.
 * Fitted flag is stamped into NOR meta by the image packer; the access map
 * lives in the rescue payload (organizer/qspi_map.h), not here.
 */
bool recovery_qspi_available(void)
{
    const nor_meta_t *meta = (const nor_meta_t *)(uintptr_t)META_BASE;
    return meta->magic == K3_MAGIC_MD && meta->reserved0 == 1u;
}
