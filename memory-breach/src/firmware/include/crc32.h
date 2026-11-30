/* AERO-03 — CRC-32/ISO-HDLC (parametry zamrozone w specyfikacji). */
#ifndef AERO_CRC32_H
#define AERO_CRC32_H

#include <stdint.h>
#include <stddef.h>

/*
 * CRC-32/ISO-HDLC (aka CRC-32, PKZIP, PNG):
 *   polynomial: 0xEDB88320 (reflected)
 *   initial:    0xFFFFFFFF
 *   xorout:     0xFFFFFFFF
 * Wartosc kontrolna: crc32_buf("123456789") == 0xCBF43926.
 */
uint32_t crc32_buf(const uint8_t *data, size_t len);

#endif /* AERO_CRC32_H */
