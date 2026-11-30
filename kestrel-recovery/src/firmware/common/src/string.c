#include "kstring.h"

#include <stddef.h>
#include <stdint.h>

void *memset(void *dest, int value, size_t length)
{
    uint8_t *bytes = (uint8_t *)dest;
    const uint8_t fill = (uint8_t)value;
    for (size_t i = 0u; i < length; ++i) {
        bytes[i] = fill;
    }
    return dest;
}

void *memcpy(void *dest, const void *src, size_t length)
{
    uint8_t *out = (uint8_t *)dest;
    const uint8_t *in = (const uint8_t *)src;
    for (size_t i = 0u; i < length; ++i) {
        out[i] = in[i];
    }
    return dest;
}
