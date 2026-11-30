#ifndef KESTREL_FLIGHT_QSPI_H
#define KESTREL_FLIGHT_QSPI_H

#include <stddef.h>
#include <stdint.h>

#include "qspi_map.h"

void qspi_init(void);

/* Read `length` bytes from absolute SPI-NOR offset into `out`. */
void qspi_read(uint32_t offset, uint8_t *out, size_t length);

/* Load and CRC-check the incident capsule payload. Returns payload length. */
int qspi_load_capsule(uint8_t *out, size_t out_cap, uint32_t *payload_len_out);

#endif
