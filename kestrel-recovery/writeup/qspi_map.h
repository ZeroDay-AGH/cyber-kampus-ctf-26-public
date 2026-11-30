#ifndef KESTREL_ORGANIZER_QSPI_MAP_H
#define KESTREL_ORGANIZER_QSPI_MAP_H

#include <stdint.h>

/*
 * Organizer / rescue / flight_test only. Do NOT include this from Mask-ROM,
 * recovery bootloader, or diagnostic FSW — those binaries must not embed the
 * recorder controller address or capsule layout.
 *
 * Host (mps2-an385):
 *   -drive file=recorder.img,if=none,format=raw,id=qspi0,snapshot=on
 *   -device m25p80,drive=qspi0,bus=ssi
 *
 * On current QEMU, `bus=ssi` attaches to the Shield1 PL022 at 0x40027000
 * (not the External-ADC PL022 at 0x40025000).
 */

#define QSPI_CONTROLLER_BASE   0x40027000u
#define QSPI_IMAGE_SIZE        0x00100000u /* 1 MiB — QEMU m25p80 */

#define QSPI_CAPSULE_OFFSET    0x00000000u
#define QSPI_CAPSULE_MAX       0x00010000u

#define K3_MAGIC_RC            0x4352334Bu /* K3RC */
#define QSPI_CAPSULE_VERSION   0x00010000u
#define QSPI_CAPSULE_HEADER_SIZE 32u

typedef struct __attribute__((packed)) {
    uint32_t magic;
    uint32_t version;
    uint32_t header_size;
    uint32_t payload_size;
    uint32_t crc32;
    uint32_t reserved0;
    uint32_t reserved1;
    uint32_t reserved2;
} qspi_capsule_header_t;

#endif
