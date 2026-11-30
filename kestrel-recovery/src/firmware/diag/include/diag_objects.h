#ifndef KESTREL_DIAG_OBJECTS_H
#define KESTREL_DIAG_OBJECTS_H

#include <stdint.h>

#define DIAG_EEPROM_HEADER_SIZE 8u
#define DIAG_READ_MAX_BYTES     256u
#define DIAG_WRITE_CHUNK_MAX    256u

/*
 * EEPROM write-open body.
 *
 * `offset` is documented as flight-relative (0 = first byte of the flight
 * slot). Destination is resolved as FLIGHT_BASE + offset (uint32).
 */
typedef struct __attribute__((packed)) {
    uint32_t offset; /* flight-relative (see resolve wrap note in diag_flash) */
    uint32_t length;
} eeprom_hdr_t;

_Static_assert(sizeof(eeprom_hdr_t) == DIAG_EEPROM_HEADER_SIZE, "eeprom hdr");

#endif
