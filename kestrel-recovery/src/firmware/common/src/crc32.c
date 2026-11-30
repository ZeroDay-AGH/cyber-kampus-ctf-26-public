#include "crc32.h"

#include <stddef.h>
#include <stdint.h>

uint32_t crc32_ieee_init(void)
{
    return 0xFFFFFFFFu;
}

uint32_t crc32_ieee_update(uint32_t crc, const void *data, size_t length)
{
    const uint8_t *bytes = (const uint8_t *)data;
    for (size_t i = 0u; i < length; ++i) {
        crc ^= (uint32_t)bytes[i];
        for (uint32_t bit = 0u; bit < 8u; ++bit) {
            const uint32_t mask = (uint32_t)-(int32_t)(crc & 1u);
            crc = (crc >> 1u) ^ (0xEDB88320u & mask);
        }
    }
    return crc;
}

uint32_t crc32_ieee_final(uint32_t crc)
{
    return ~crc;
}

uint32_t crc32_ieee(const void *data, size_t length)
{
    return crc32_ieee_final(crc32_ieee_update(crc32_ieee_init(), data, length));
}
