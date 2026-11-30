#ifndef KESTREL_CRC16_H
#define KESTREL_CRC16_H

#include <stddef.h>
#include <stdint.h>

/* CRC-16/CCITT-FALSE (init 0xFFFF, poly 0x1021, no final XOR). */
uint16_t crc16_ccitt_false(const uint8_t *bytes, size_t length);

#endif
