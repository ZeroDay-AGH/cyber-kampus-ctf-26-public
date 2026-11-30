#ifndef KESTREL_IMAGE_FORMAT_H
#define KESTREL_IMAGE_FORMAT_H

#include <stdint.h>

/* Little-endian fourCC helpers: 'K3xx' */
#define K3_MAGIC_BL   0x4C42334Bu /* K3BL */
#define K3_MAGIC_MD   0x444D334Bu /* K3MD */
#define K3_MAGIC_FL   0x4C46334Bu /* K3FL */

#define BL_HEADER_SIZE     32u
#define META_HEADER_SIZE   32u
#define FLIGHT_HEADER_SIZE 80u

#define ED25519_PUBLIC_KEY_SIZE 32u
#define ED25519_SIGNATURE_SIZE  64u

/*
 * Recovery-bootloader bank image (Bank A / Bank B).
 * crc32 covers the full bank image with this field held at zero.
 */
typedef struct __attribute__((packed)) {
    uint32_t magic;      /* K3_MAGIC_BL */
    uint32_t length;     /* total bytes: header + payload */
    uint32_t entry;      /* payload entry offset from start of payload (=0) */
    uint32_t generation; /* monotonic bank generation */
    uint32_t version;    /* e.g. 0x00030800 = 3.8.0 */
    uint32_t crc32;
    uint32_t reserved0;
    uint32_t reserved1;
} bl_header_t;

typedef struct __attribute__((packed)) {
    uint32_t magic;       /* K3_MAGIC_MD */
    uint32_t active_bank; /* 0 = A, 1 = B */
    uint32_t generation_a;
    uint32_t generation_b;
    uint32_t reserved_crc; /* unused (layout placeholder) */
    uint32_t reserved0;    /* 1 = external recorder fitted (presence only) */
    uint32_t reserved1;
    uint32_t reserved2;
} nor_meta_t;

/*
 * Flight-image slot. Signature is Ed25519 over the payload bytes only
 * (everything after this header).
 */
typedef struct __attribute__((packed)) {
    uint32_t magic;       /* K3_MAGIC_FL */
    uint32_t header_size; /* sizeof(flight_header_t) */
    uint32_t payload_size;
    uint32_t entry;       /* Cortex-M vector base if payload is bare-metal */
    uint8_t  signature[ED25519_SIGNATURE_SIZE];
} flight_header_t;

#endif
