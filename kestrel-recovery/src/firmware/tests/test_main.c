#include "harness.h"

#include "crc16.h"
#include "crc32.h"
#include "diag.h"
#include "diag_flash.h"
#include "diag_objects.h"
#include "diag_protocol.h"
#include "image_format.h"
#include "nor_map.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void seed_meta(uint32_t active, uint32_t gen_a, uint32_t gen_b)
{
    nor_meta_t meta;
    uint8_t *nor = diag_test_nor();

    memset(&meta, 0, sizeof(meta));
    meta.magic = K3_MAGIC_MD;
    meta.active_bank = active;
    meta.generation_a = gen_a;
    meta.generation_b = gen_b;
    meta.reserved0 = 1u;
    memcpy(nor + META_BASE, &meta, sizeof(meta));
}

static void seed_junk_flight(void)
{
    flight_header_t hdr;
    memset(&hdr, 0, sizeof(hdr));
    hdr.magic = K3_MAGIC_FL;
    hdr.header_size = FLIGHT_HEADER_SIZE;
    hdr.payload_size = 16u;
    memcpy(diag_test_nor() + FLIGHT_BASE, &hdr, sizeof(hdr));
}

static void seed_bank_a_minimal(void)
{
    uint32_t magic = K3_MAGIC_BL;
    memcpy(diag_test_nor() + BANK_A_BASE, &magic, sizeof(magic));
}

static void build_kd_frame(uint8_t cmd, const uint8_t *body, uint16_t body_len, uint8_t *out, size_t *out_len)
{
    uint8_t covered[4u + KD_MAX_BODY];
    uint16_t covered_len;
    uint16_t crc;
    size_t n = 0u;

    out[n++] = KD_SYNC0;
    out[n++] = KD_SYNC1;
    out[n++] = KD_VERSION;
    out[n++] = cmd;
    out[n++] = (uint8_t)(body_len & 0xFFu);
    out[n++] = (uint8_t)((body_len >> 8) & 0xFFu);

    covered[0] = KD_VERSION;
    covered[1] = cmd;
    covered[2] = (uint8_t)(body_len & 0xFFu);
    covered[3] = (uint8_t)((body_len >> 8) & 0xFFu);
    covered_len = 4u;
    if (body_len > 0u) {
        memcpy(&out[n], body, body_len);
        memcpy(&covered[4], body, body_len);
        n += body_len;
        covered_len = (uint16_t)(4u + body_len);
    }

    crc = crc16_ccitt_false(covered, covered_len);
    out[n++] = (uint8_t)((crc >> 8) & 0xFFu);
    out[n++] = (uint8_t)(crc & 0xFFu);
    *out_len = n;
}

static void feed_cmd(uint8_t cmd, const uint8_t *body, uint16_t body_len)
{
    uint8_t frame[KD_MAX_FRAME];
    size_t frame_len = 0u;
    build_kd_frame(cmd, body, body_len, frame, &frame_len);
    diag_test_feed_bytes(frame, frame_len);
}

static void build_eeprom_header(
    uint32_t offset,
    uint32_t length,
    uint8_t *out
)
{
    eeprom_hdr_t hdr;
    hdr.offset = offset;
    hdr.length = length;
    memcpy(out, &hdr, sizeof(hdr));
}

static uint32_t flight_wrap_offset(uint32_t abs_nor)
{
    return abs_nor - FLIGHT_BASE;
}

static void test_crc16_vector(void)
{
    static const char text[] = "123456789";
    CHECK(crc16_ccitt_false((const uint8_t *)text, 9u) == 0x29B1u);
}

static void test_banner(void)
{
    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    diag_test_reset();
    diag_init();
    diag_emit_banner();
    harness_expect_contains("K3DIAG/1 OK FSW=4.1 MODE=DIAGNOSTIC PROTO=KD/1\n");
    harness_expect_contains("K3DIAG/1 READY\n");
    CHECK(strstr(diag_test_output(), "diag>") == NULL);
}

static void test_status(void)
{
    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    seed_junk_flight();
    diag_test_reset();
    diag_init();
    feed_cmd(KD_CMD_STATUS, NULL, 0u);
    harness_expect_contains(
        "K3DIAG/1 OK CHECK=STATUS MODE=DIAGNOSTIC FSW=4.1 PROTO=KD/1 "
        "BL=A BL_BASE=00010000 ALT_BL=00050000 META=00004000"
    );
    harness_expect_contains("WSTATE=IDLE");
}

static void test_bad_crc(void)
{
    uint8_t frame[8];
    size_t n = 0u;

    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    diag_test_reset();
    diag_init();

    frame[n++] = KD_SYNC0;
    frame[n++] = KD_SYNC1;
    frame[n++] = KD_VERSION;
    frame[n++] = KD_CMD_STATUS;
    frame[n++] = 0u;
    frame[n++] = 0u;
    frame[n++] = 0xFFu;
    frame[n++] = 0xFFu;
    diag_test_feed_bytes(frame, n);
    harness_expect_contains("K3DIAG/1 ERR CODE=CRC\n");
}

static void test_unknown_command(void)
{
    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    diag_test_reset();
    diag_init();
    feed_cmd(0x7Fu, NULL, 0u);
    harness_expect_contains("K3DIAG/1 ERR CODE=COMMAND\n");
}

static void test_eeprom_read_flight_and_bootloader(void)
{
    uint8_t body[5];
    uint32_t off;

    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    seed_junk_flight();
    seed_bank_a_minimal();
    diag_test_reset();
    diag_init();

    off = FLIGHT_BASE;
    body[0] = (uint8_t)(off & 0xFFu);
    body[1] = (uint8_t)((off >> 8) & 0xFFu);
    body[2] = (uint8_t)((off >> 16) & 0xFFu);
    body[3] = (uint8_t)((off >> 24) & 0xFFu);
    body[4] = 4u;
    feed_cmd(KD_CMD_READ, body, 5u);
    harness_expect_contains("CHECK=EEPROM DATA=READ");
    harness_expect_contains("HEX=4B33464C");

    off = BANK_A_BASE;
    body[0] = (uint8_t)(off & 0xFFu);
    body[1] = (uint8_t)((off >> 8) & 0xFFu);
    body[2] = (uint8_t)((off >> 16) & 0xFFu);
    body[3] = (uint8_t)((off >> 24) & 0xFFu);
    body[4] = 4u;
    feed_cmd(KD_CMD_READ, body, 5u);
    harness_expect_contains("CHECK=EEPROM DATA=READ");
    harness_expect_contains("OFF=00010000");

    /* Wire len 0 means 256 bytes. */
    body[4] = 0u;
    feed_cmd(KD_CMD_READ, body, 5u);
    harness_expect_contains("CHECK=EEPROM DATA=READ");
    harness_expect_contains("LEN=256");

    /* Mask-ROM / diag / peripheral MMIO are not READ targets. */
    off = MASKROM_BASE;
    body[0] = (uint8_t)(off & 0xFFu);
    body[1] = (uint8_t)((off >> 8) & 0xFFu);
    body[2] = (uint8_t)((off >> 16) & 0xFFu);
    body[3] = (uint8_t)((off >> 24) & 0xFFu);
    body[4] = 4u;
    feed_cmd(KD_CMD_READ, body, 5u);
    harness_expect_contains("K3DIAG/1 ERR CODE=POLICY\n");

    off = DIAG_BASE;
    body[0] = (uint8_t)(off & 0xFFu);
    body[1] = (uint8_t)((off >> 8) & 0xFFu);
    body[2] = (uint8_t)((off >> 16) & 0xFFu);
    body[3] = (uint8_t)((off >> 24) & 0xFFu);
    feed_cmd(KD_CMD_READ, body, 5u);
    harness_expect_contains("K3DIAG/1 ERR CODE=POLICY\n");

    /* SSI/QSPI controller base (organizer map) — outside guest NOR window. */
    off = 0x40027000u;
    body[0] = (uint8_t)(off & 0xFFu);
    body[1] = (uint8_t)((off >> 8) & 0xFFu);
    body[2] = (uint8_t)((off >> 16) & 0xFFu);
    body[3] = (uint8_t)((off >> 24) & 0xFFu);
    feed_cmd(KD_CMD_READ, body, 5u);
    harness_expect_contains("K3DIAG/1 ERR CODE=RANGE\n");

    off = NOR_IMAGE_SIZE;
    body[0] = (uint8_t)(off & 0xFFu);
    body[1] = (uint8_t)((off >> 8) & 0xFFu);
    body[2] = (uint8_t)((off >> 16) & 0xFFu);
    body[3] = (uint8_t)((off >> 24) & 0xFFu);
    feed_cmd(KD_CMD_READ, body, 5u);
    harness_expect_contains("K3DIAG/1 ERR CODE=RANGE\n");
}

static void test_honest_flight_eeprom_write(void)
{
    uint8_t hdr[DIAG_EEPROM_HEADER_SIZE];
    const uint8_t payload[] = {0x11, 0x22, 0x33, 0x44};

    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    build_eeprom_header(
        0u,
        (uint32_t)sizeof(payload),
        hdr
    );

    diag_test_reset();
    diag_init();

    feed_cmd(KD_CMD_WRITE_OPEN, hdr, DIAG_EEPROM_HEADER_SIZE);
    harness_expect_contains("CHECK=EEPROM DATA=OPEN");
    harness_expect_contains("DEST=000B0000");

    feed_cmd(KD_CMD_WRITE_DATA, payload, (uint16_t)sizeof(payload));
    harness_expect_contains("CHECK=EEPROM DATA=WRITE");
    harness_expect_contains("LEFT=0");

    feed_cmd(KD_CMD_WRITE_COMMIT, NULL, 0u);
    harness_expect_contains("CHECK=EEPROM DATA=COMMIT");
    CHECK(memcmp(diag_test_nor() + FLIGHT_BASE, payload, sizeof(payload)) == 0);
}

static void test_wraparound_inactive_bank(void)
{
    uint8_t hdr[DIAG_EEPROM_HEADER_SIZE];
    const uint8_t payload[] = {0xDE, 0xAD, 0xBE, 0xEF};

    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    build_eeprom_header(
        flight_wrap_offset(BANK_B_BASE),
        (uint32_t)sizeof(payload),
        hdr
    );

    diag_test_reset();
    diag_init();

    feed_cmd(KD_CMD_WRITE_OPEN, hdr, DIAG_EEPROM_HEADER_SIZE);
    harness_expect_contains("DEST=00050000");

    feed_cmd(KD_CMD_WRITE_DATA, payload, (uint16_t)sizeof(payload));
    feed_cmd(KD_CMD_WRITE_COMMIT, NULL, 0u);
    CHECK(memcmp(diag_test_nor() + BANK_B_BASE, payload, sizeof(payload)) == 0);
}

static void test_relative_past_flight_denied(void)
{
    uint8_t hdr[DIAG_EEPROM_HEADER_SIZE];

    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    build_eeprom_header(
        FLIGHT_SIZE - 2u,
        4u,
        hdr
    );

    diag_test_reset();
    diag_init();
    feed_cmd(KD_CMD_WRITE_OPEN, hdr, DIAG_EEPROM_HEADER_SIZE);
    harness_expect_contains("K3DIAG/1 ERR CODE=RANGE\n");
}

static void test_active_bank_policy_deny(void)
{
    uint8_t hdr[DIAG_EEPROM_HEADER_SIZE];

    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    build_eeprom_header(
        flight_wrap_offset(BANK_A_BASE),
        4u,
        hdr
    );

    diag_test_reset();
    diag_init();
    feed_cmd(KD_CMD_WRITE_OPEN, hdr, DIAG_EEPROM_HEADER_SIZE);
    harness_expect_contains("K3DIAG/1 ERR CODE=POLICY\n");
}

static void test_wraparound_meta_write_and_reboot(void)
{
    nor_meta_t meta;
    uint8_t hdr[DIAG_EEPROM_HEADER_SIZE];
    uint8_t meta_bytes[sizeof(nor_meta_t)];

    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    diag_test_clear_reboot();

    memset(&meta, 0, sizeof(meta));
    meta.magic = K3_MAGIC_MD;
    meta.active_bank = 1u;
    meta.generation_a = 1u;
    meta.generation_b = 2u;
    meta.reserved0 = 1u;
    memcpy(meta_bytes, &meta, sizeof(meta));

    build_eeprom_header(
        flight_wrap_offset(META_BASE),
        (uint32_t)sizeof(meta_bytes),
        hdr
    );

    diag_test_reset();
    diag_init();
    feed_cmd(KD_CMD_WRITE_OPEN, hdr, DIAG_EEPROM_HEADER_SIZE);
    harness_expect_contains("DEST=00004000");

    feed_cmd(KD_CMD_WRITE_DATA, meta_bytes, (uint16_t)sizeof(meta_bytes));
    feed_cmd(KD_CMD_WRITE_COMMIT, NULL, 0u);
    CHECK(diag_meta_read(&meta));
    CHECK(meta.active_bank == 1u);

    feed_cmd(KD_CMD_REBOOT, NULL, 0u);
    harness_expect_contains("CHECK=REBOOT");
    CHECK(diag_test_reboot_requested());
}

static void test_no_ltcp_surface(void)
{
    diag_test_nor_reset();
    seed_meta(0u, 1u, 1u);
    diag_test_reset();
    diag_init();
    diag_emit_banner();
    feed_cmd(KD_CMD_STATUS, NULL, 0u);
    CHECK(strstr(diag_test_output(), "LTCP") == NULL);
    CHECK(strstr(diag_test_output(), "SEED=") == NULL);
    CHECK(strstr(diag_test_output(), "LOCAL_PROOF") == NULL);
}

static void test_crc32_ieee(void)
{
    static const char text[] = "123456789";
    CHECK(crc32_ieee(text, 9u) == 0xCBF43926u);
}

int main(void)
{
    test_crc16_vector();
    test_banner();
    test_status();
    test_bad_crc();
    test_unknown_command();
    test_eeprom_read_flight_and_bootloader();
    test_honest_flight_eeprom_write();
    test_wraparound_inactive_bank();
    test_relative_past_flight_denied();
    test_active_bank_policy_deny();
    test_wraparound_meta_write_and_reboot();
    test_no_ltcp_surface();
    test_crc32_ieee();
    (void)printf(
        "firmware tests: PASS (%u checks)\n",
        (unsigned int)harness_checks_run()
    );
    return EXIT_SUCCESS;
}
