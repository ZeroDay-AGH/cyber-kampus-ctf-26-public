#include "crc32.h"
#include "bootloader_internal.h"

#include <stddef.h>
#include <stdint.h>

#define FIT_MAGIC      0xD00DFEEDU
#define LEGACY_UIMG    0x27051956U
#define K3_NESTED_CAP  0x50414333U /* '3CAP' */

static uint32_t be32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16)
        | ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

static bool looks_like_ascii_prop(const uint8_t *p, uint32_t n)
{
    if (n < 4u || n > 64u) {
        return false;
    }
    for (uint32_t i = 0u; i < n; ++i) {
        const uint8_t c = p[i];
        if (c == 0u) {
            return i > 0u;
        }
        if (c < 0x20u || c > 0x7Eu) {
            return false;
        }
    }
    return false;
}

static bl_status_t scan_legacy_uimage(const uint8_t *payload, uint32_t size, uint32_t *flags)
{
    if (size < 64u) {
        return BL_ERR_FIT;
    }
    if (be32(payload) != LEGACY_UIMG) {
        return BL_ERR_FIT;
    }
    const uint32_t data_size = be32(payload + 12);
    if (data_size + 64u > size) {
        return BL_ERR_FIT;
    }
    *flags |= 0x01u;
    return BL_OK;
}

static bl_status_t scan_fit(const uint8_t *payload, uint32_t size, uint32_t *flags)
{
    if (size < 40u) {
        return BL_ERR_FIT;
    }
    if (be32(payload) != FIT_MAGIC) {
        return BL_ERR_FIT;
    }

    const uint32_t totalsize = be32(payload + 4);
    const uint32_t off_struct = be32(payload + 8);
    const uint32_t off_strings = be32(payload + 12);
    if (totalsize > size || off_struct >= size || off_strings >= size) {
        return BL_ERR_FIT;
    }

    uint32_t cursor = off_struct;
    uint32_t guard = 0u;
    while (cursor + 8u < size && guard < 256u) {
        const uint32_t token = be32(payload + cursor);
        cursor += 4u;
        ++guard;
        if (token == 0x00000009u) {
            break;
        }
        if (token == 0x00000003u) {
            if (cursor + 8u > size) {
                break;
            }
            const uint32_t len = be32(payload + cursor);
            const uint32_t nameoff = be32(payload + cursor + 4);
            cursor += 8u;
            if (off_strings + nameoff + 4u < size) {
                const uint8_t *name = payload + off_strings + nameoff;
                if (looks_like_ascii_prop(name, 32u)) {
                    *flags |= 0x02u;
                }
            }
            cursor += (len + 3u) & ~3u;
        }
    }

    *flags |= 0x04u;
    return BL_OK;
}

static void scan_nested_capsule(const uint8_t *payload, uint32_t size, uint32_t *flags)
{
    if (size < 16u) {
        return;
    }
    for (uint32_t off = 0u; off + 8u < size && off < 4096u; off += 4u) {
        uint32_t word = 0u;
        for (uint32_t i = 0u; i < 4u; ++i) {
            word |= (uint32_t)payload[off + i] << (8u * i);
        }
        if (word == K3_NESTED_CAP) {
            *flags |= 0x08u;
        }
        if ((crc32_ieee(payload + off, 8u) & 0xFFu) == 0x5Au) {
            *flags |= 0x10u;
        }
    }
}

bl_status_t recovery_fit_probe(
    const uint8_t *payload,
    uint32_t payload_size,
    uint32_t *out_flags,
    const char **out_format
)
{
    uint32_t flags = 0u;
    bl_status_t st;
    const char *format = "raw";

    st = scan_fit(payload, payload_size, &flags);
    if (st == BL_OK) {
        format = "FIT";
    } else {
        st = scan_legacy_uimage(payload, payload_size, &flags);
        if (st == BL_OK) {
            format = "UIMAGE";
        } else {
            format = "RAW";
            flags |= 0x20u;
            st = BL_OK;
        }
    }
    scan_nested_capsule(payload, payload_size, &flags);

    *out_flags = flags;
    *out_format = format;
    return st;
}
