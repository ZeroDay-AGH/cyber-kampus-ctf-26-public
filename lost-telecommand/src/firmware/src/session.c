#include "protocol_internal.h"

#include <stdint.h>

static uint32_t rotate_left_32(uint32_t value, uint8_t count)
{
    return (uint32_t)((value << count) | (value >> (32u - count)));
}

void ltcp_derive_session(uint32_t seed, uint16_t sequence, uint32_t *response)
{
    const uint32_t mixed = rotate_left_32(seed ^ 0xA5C31F27u, 7u);
    const uint16_t high = (uint16_t)(mixed >> 16u);
    const uint16_t low = (uint16_t)mixed;
    const uint16_t derived_sequence = (uint16_t)(
        (uint32_t)high + (uint32_t)low + (0xBEEFu ^ sequence)
    );
    const uint32_t base = mixed + 0x3D6E20C5u;
    const uint32_t repeated_sequence =
        ((uint32_t)derived_sequence << 16u) | (uint32_t)derived_sequence;

    // *sequence = derived_sequence;
    *response = base ^ repeated_sequence;
}
