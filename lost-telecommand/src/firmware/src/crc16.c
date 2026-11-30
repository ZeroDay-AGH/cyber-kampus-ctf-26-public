#include "protocol_internal.h"

#include <stdint.h>

uint16_t ltcp_crc16_ccitt_false(const uint8_t *bytes, uint32_t length)
{
    uint16_t crc = 0xFFFFu;

    for (uint32_t index = 0u; index < length; ++index) {
        crc ^= (uint16_t)((uint16_t)bytes[index] << 8u);
        for (uint8_t bit = 0u; bit < 8u; ++bit) {
            if ((crc & 0x8000u) != 0u) {
                crc = (uint16_t)((uint16_t)(crc << 1u) ^ 0x1021u);
            } else {
                crc = (uint16_t)(crc << 1u);
            }
        }
    }

    return crc;
}
