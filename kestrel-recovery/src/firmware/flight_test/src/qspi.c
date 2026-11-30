#include "flight_qspi.h"

#include "crc32.h"

#include <stddef.h>
#include <stdint.h>

/*
 * Minimal PL022 (SSI) + m25p80 READ driver for the organizer flight_test
 * image. Speaks only the SPI-NOR read path needed to pull the K3RC capsule.
 *
 * Note: the MPS2 PL022 has no guest-controlled CS line, and the m25p80 is
 * left selected for the life of the SSI attachment. Issue one continuous
 * READ per logical operation — do not restart 0x03 mid-stream.
 */

typedef struct {
    volatile uint32_t cr0;
    volatile uint32_t cr1;
    volatile uint32_t dr;
    volatile uint32_t sr;
    volatile uint32_t cpsr;
} pl022_regs_t;

#define PL022 ((pl022_regs_t *)(uintptr_t)QSPI_CONTROLLER_BASE)

#define SSPSR_TNF (1u << 1)
#define SSPSR_RNE (1u << 2)
#define SSPSR_BSY (1u << 4)

#define SSPCR1_SSE (1u << 1)

#define M25_CMD_READ 0x03u

static uint8_t pl022_xfer(uint8_t tx)
{
    while ((PL022->sr & SSPSR_TNF) == 0u) {
    }
    PL022->dr = tx;
    while ((PL022->sr & SSPSR_RNE) == 0u) {
    }
    return (uint8_t)(PL022->dr & 0xFFu);
}

void qspi_init(void)
{
    PL022->cr1 = 0u;
    PL022->cpsr = 2u;
    PL022->cr0 = 0x0007u;
    PL022->cr1 = SSPCR1_SSE;

    while ((PL022->sr & SSPSR_RNE) != 0u) {
        (void)PL022->dr;
    }
}

void qspi_read(uint32_t offset, uint8_t *out, size_t length)
{
    size_t i;

    if (out == NULL || length == 0u) {
        return;
    }

    (void)pl022_xfer(M25_CMD_READ);
    (void)pl022_xfer((uint8_t)((offset >> 16) & 0xFFu));
    (void)pl022_xfer((uint8_t)((offset >> 8) & 0xFFu));
    (void)pl022_xfer((uint8_t)(offset & 0xFFu));

    for (i = 0u; i < length; ++i) {
        out[i] = pl022_xfer(0xFFu);
    }

    while ((PL022->sr & SSPSR_BSY) != 0u) {
    }
}

int qspi_load_capsule(uint8_t *out, size_t out_cap, uint32_t *payload_len_out)
{
    uint8_t raw[QSPI_CAPSULE_HEADER_SIZE + 512u];
    qspi_capsule_header_t hdr;
    uint32_t payload_len;
    uint32_t crc;
    uint32_t total;
    size_t i;

    if (out == NULL || payload_len_out == NULL || out_cap > 512u) {
        return -1;
    }

    /*
     * First pass: pull a small window (header + up to out_cap bytes) in a
     * single SPI READ so CS never needs to toggle mid-capsule.
     */
    total = QSPI_CAPSULE_HEADER_SIZE + (uint32_t)out_cap;
    if (total > sizeof(raw)) {
        return -1;
    }
    qspi_read(QSPI_CAPSULE_OFFSET, raw, (size_t)total);

    for (i = 0u; i < sizeof(hdr); ++i) {
        ((uint8_t *)&hdr)[i] = raw[i];
    }

    if (hdr.magic != K3_MAGIC_RC) {
        return -2;
    }
    if (hdr.version != QSPI_CAPSULE_VERSION) {
        return -3;
    }
    if (hdr.header_size != QSPI_CAPSULE_HEADER_SIZE) {
        return -4;
    }

    payload_len = hdr.payload_size;
    if (payload_len == 0u
        || payload_len > (QSPI_CAPSULE_MAX - QSPI_CAPSULE_HEADER_SIZE)
        || payload_len > out_cap) {
        return -5;
    }

    for (i = 0u; i < payload_len; ++i) {
        out[i] = raw[QSPI_CAPSULE_HEADER_SIZE + i];
    }

    crc = crc32_ieee(out, (size_t)payload_len);
    if (crc != hdr.crc32) {
        return -6;
    }

    *payload_len_out = payload_len;
    return 0;
}
