#ifndef KESTREL_CRC32_H
#define KESTREL_CRC32_H

#include <stddef.h>
#include <stdint.h>

uint32_t crc32_ieee_init(void);
uint32_t crc32_ieee_update(uint32_t crc, const void *data, size_t length);
uint32_t crc32_ieee_final(uint32_t crc);
uint32_t crc32_ieee(const void *data, size_t length);

#endif
