#include "diag.h"
#include "crc16.h"
#include "diag_flash.h"
#include "diag_objects.h"
#include "diag_protocol.h"
#include "image_format.h"
#include "nor_map.h"
#include "print.h"
#include "uart.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef DIAG_TESTING
#include <string.h>
#else
#include "kstring.h"
#endif

/*
 * KD/1 binary uplink → K3DIAG/1 ASCII downlink.
 * EEPROM writes: flight-relative offset (wrap vuln in diag_flash).
 * EEPROM reads: absolute NOR offsets (banks allowed).
 */

typedef enum {
    RX_SYNC0 = 0,
    RX_SYNC1,
    RX_HEADER,
    RX_BODY,
    RX_CRC
} rx_state_t;

static rx_state_t g_rx_state;
static uint8_t g_hdr[4]; /* ver, cmd, len_lo, len_hi after sync */
static size_t g_hdr_len;
static uint8_t g_body[KD_MAX_BODY];
static uint16_t g_body_need;
static uint16_t g_body_got;
static uint8_t g_crc_buf[2];
static size_t g_crc_got;

static bool g_write_open;
static uint32_t g_write_base;
static uint32_t g_write_cap;
static uint32_t g_write_offset;

#ifdef DIAG_TESTING
#define OUTPUT_CAPACITY 8192u
static char g_test_output[OUTPUT_CAPACITY];
static size_t g_test_output_length;

void uart_init(void)
{
}

uint8_t uart_getc(void)
{
    return 0u;
}

void uart_putc(char character)
{
    if (g_test_output_length + 1u < OUTPUT_CAPACITY) {
        g_test_output[g_test_output_length] = character;
        ++g_test_output_length;
        g_test_output[g_test_output_length] = '\0';
    }
}

void uart_write(const char *text)
{
    while (*text != '\0') {
        uart_putc(*text);
        ++text;
    }
}
#endif

static void rx_reset(void)
{
    g_rx_state = RX_SYNC0;
    g_hdr_len = 0u;
    g_body_need = 0u;
    g_body_got = 0u;
    g_crc_got = 0u;
}

static void emit_flash_err(diag_flash_status_t status)
{
    const char *code = "FLASH";
    switch (status) {
    case DIAG_FLASH_OK:
        return;
    case DIAG_FLASH_ERR_ARG:
        code = "BAD_ARG";
        break;
    case DIAG_FLASH_ERR_LENGTH:
        code = "BAD_LENGTH";
        break;
    case DIAG_FLASH_ERR_POLICY:
        code = "POLICY";
        break;
    case DIAG_FLASH_ERR_RANGE:
        code = "RANGE";
        break;
    case DIAG_FLASH_ERR_META:
        code = "META";
        break;
    case DIAG_FLASH_ERR_BUSY:
        code = "BUSY";
        break;
    case DIAG_FLASH_ERR_STATE:
        code = "STATE";
        break;
    default:
        break;
    }
    print_err_code(PROTO_DIAG, code);
}

static const char *bank_letter(uint32_t active)
{
    return (active == 1u) ? "B" : "A";
}

static void write_close(void)
{
    g_write_open = false;
    g_write_offset = 0u;
    g_write_base = 0u;
    g_write_cap = 0u;
}

static void handle_status(void)
{
    nor_meta_t meta;
    uint32_t active = 0u;
    uint32_t inactive_base;

    if (diag_meta_read(&meta)) {
        active = meta.active_bank;
    }
    inactive_base = (active == 0u) ? BANK_B_BASE : BANK_A_BASE;

    print_ok(PROTO_DIAG);
    print_field("CHECK", "STATUS");
    print_field("MODE", "DIAGNOSTIC");
    print_field("FSW", "4.1");
    print_field("PROTO", "KD/1");
    print_field("BL", bank_letter(active));
    print_field_hex32("BL_BASE", (active == 0u) ? BANK_A_BASE : BANK_B_BASE);
    print_field_hex32("ALT_BL", inactive_base);
    print_field_hex32("META", META_BASE);
    print_field("SLOT", "FLIGHT");
    print_field_hex32("FLIGHT", FLIGHT_BASE);
    print_field("WSTATE", g_write_open ? "OPEN" : "IDLE");
    print_end();
}

static void handle_read(const uint8_t *body, uint16_t length)
{
    uint32_t offset;
    uint16_t nbytes;
    uint8_t buf[DIAG_READ_MAX_BYTES];
    diag_flash_status_t status;
    uint32_t i;

    if (length != 5u) {
        print_err_code(PROTO_DIAG, "PAYLOAD");
        return;
    }
    offset = (uint32_t)body[0]
        | ((uint32_t)body[1] << 8)
        | ((uint32_t)body[2] << 16)
        | ((uint32_t)body[3] << 24);
    /* Wire len is u8; 0 means DIAG_READ_MAX_BYTES (256). */
    nbytes = (body[4] == 0u) ? (uint16_t)DIAG_READ_MAX_BYTES : (uint16_t)body[4];

    status = diag_eeprom_read(offset, buf, (size_t)nbytes);
    if (status != DIAG_FLASH_OK) {
        emit_flash_err(status);
        return;
    }

    print_ok(PROTO_DIAG);
    print_field("CHECK", "EEPROM");
    print_field("DATA", "READ");
    print_field_hex32("OFF", offset);
    print_field_u32("LEN", (uint32_t)nbytes);
    uart_write(" HEX=");
    for (i = 0u; i < (uint32_t)nbytes; ++i) {
        print_hex8(buf[i]);
    }
    print_end();
}

static void handle_write_open(const uint8_t *body, uint16_t length)
{
    eeprom_hdr_t hdr;
    diag_flash_status_t status;

    if (g_write_open) {
        print_err_code(PROTO_DIAG, "BUSY");
        return;
    }
    if (length != DIAG_EEPROM_HEADER_SIZE) {
        print_err_code(PROTO_DIAG, "BAD_HEADER");
        return;
    }

    (void)memcpy(&hdr, body, sizeof(hdr));
    status = diag_eeprom_validate_open(&hdr);
    if (status != DIAG_FLASH_OK) {
        emit_flash_err(status);
        return;
    }

    status = diag_eeprom_resolve_dest(&hdr, &g_write_base, &g_write_cap);
    if (status != DIAG_FLASH_OK) {
        emit_flash_err(status);
        return;
    }

    g_write_offset = 0u;
    g_write_open = true;

    print_ok(PROTO_DIAG);
    print_field("CHECK", "EEPROM");
    print_field("DATA", "OPEN");
    print_field_u32("LEN", g_write_cap);
    print_field_hex32("DEST", g_write_base);
    print_end();
}

static void handle_write_data(const uint8_t *body, uint16_t length)
{
    diag_flash_status_t status;

    if (!g_write_open) {
        print_err_code(PROTO_DIAG, "STATE");
        return;
    }
    if (length < 1u || length > DIAG_WRITE_CHUNK_MAX) {
        print_err_code(PROTO_DIAG, "LENGTH");
        return;
    }

    status = diag_nor_write(
        g_write_base,
        g_write_offset,
        body,
        (size_t)length,
        g_write_cap
    );
    if (status != DIAG_FLASH_OK) {
        emit_flash_err(status);
        return;
    }

    g_write_offset += (uint32_t)length;

    print_ok(PROTO_DIAG);
    print_field("CHECK", "EEPROM");
    print_field("DATA", "WRITE");
    print_field_u32("OFF", g_write_offset);
    print_field_u32("LEFT", g_write_cap - g_write_offset);
    print_end();
}

static void handle_write_commit(void)
{
    if (!g_write_open) {
        print_err_code(PROTO_DIAG, "STATE");
        return;
    }
    if (g_write_offset != g_write_cap) {
        print_err_code(PROTO_DIAG, "INCOMPLETE");
        return;
    }

    print_ok(PROTO_DIAG);
    print_field("CHECK", "EEPROM");
    print_field("DATA", "COMMIT");
    print_field_u32("LEN", g_write_offset);
    print_end();
    write_close();
}

static void handle_write_abort(void)
{
    write_close();
    print_ok(PROTO_DIAG);
    print_field("CHECK", "EEPROM");
    print_field("DATA", "ABORT");
    print_end();
}

static void handle_reboot(void)
{
    print_ok(PROTO_DIAG);
    print_field("CHECK", "REBOOT");
    print_end();
    diag_system_reset();
}

static void dispatch_frame(uint8_t cmd, const uint8_t *body, uint16_t length)
{
    switch (cmd) {
    case KD_CMD_STATUS:
        if (length != 0u) {
            print_err_code(PROTO_DIAG, "PAYLOAD");
            return;
        }
        handle_status();
        break;
    case KD_CMD_READ:
        handle_read(body, length);
        break;
    case KD_CMD_WRITE_OPEN:
        handle_write_open(body, length);
        break;
    case KD_CMD_WRITE_DATA:
        handle_write_data(body, length);
        break;
    case KD_CMD_WRITE_COMMIT:
        if (length != 0u) {
            print_err_code(PROTO_DIAG, "PAYLOAD");
            return;
        }
        handle_write_commit();
        break;
    case KD_CMD_WRITE_ABORT:
        if (length != 0u) {
            print_err_code(PROTO_DIAG, "PAYLOAD");
            return;
        }
        handle_write_abort();
        break;
    case KD_CMD_REBOOT:
        if (length != 0u) {
            print_err_code(PROTO_DIAG, "PAYLOAD");
            return;
        }
        handle_reboot();
        break;
    default:
        print_err_code(PROTO_DIAG, "COMMAND");
        break;
    }
}

static void frame_complete(void)
{
    uint8_t covered[4u + KD_MAX_BODY];
    uint16_t covered_len;
    uint16_t expect;
    uint16_t got;
    uint8_t cmd;

    if (g_hdr[0] != KD_VERSION) {
        print_err_code(PROTO_DIAG, "VERSION");
        rx_reset();
        return;
    }

    covered[0] = g_hdr[0];
    covered[1] = g_hdr[1];
    covered[2] = g_hdr[2];
    covered[3] = g_hdr[3];
    covered_len = 4u;
    if (g_body_need > 0u) {
        (void)memcpy(&covered[4], g_body, (size_t)g_body_need);
        covered_len = (uint16_t)(4u + g_body_need);
    }

    expect = crc16_ccitt_false(covered, (size_t)covered_len);
    got = (uint16_t)(((uint16_t)g_crc_buf[0] << 8) | (uint16_t)g_crc_buf[1]);
    if (got != expect) {
        print_err_code(PROTO_DIAG, "CRC");
        rx_reset();
        return;
    }

    cmd = g_hdr[1];
    dispatch_frame(cmd, g_body, g_body_need);
    rx_reset();
}

void diag_init(void)
{
    rx_reset();
    write_close();
}

void diag_emit_banner(void)
{
    print_ok(PROTO_DIAG);
    print_field("FSW", "4.1");
    print_field("MODE", "DIAGNOSTIC");
    print_field("PROTO", "KD/1");
    print_end();
    print_ready(PROTO_DIAG);
}

void diag_receive_byte(uint8_t byte)
{
    switch (g_rx_state) {
    case RX_SYNC0:
        if (byte == KD_SYNC0) {
            g_rx_state = RX_SYNC1;
        }
        break;

    case RX_SYNC1:
        if (byte == KD_SYNC1) {
            g_hdr_len = 0u;
            g_rx_state = RX_HEADER;
        } else if (byte == KD_SYNC0) {
            g_rx_state = RX_SYNC1;
        } else {
            g_rx_state = RX_SYNC0;
        }
        break;

    case RX_HEADER:
        g_hdr[g_hdr_len] = byte;
        ++g_hdr_len;
        if (g_hdr_len >= 4u) {
            g_body_need = (uint16_t)(
                (uint16_t)g_hdr[2] | ((uint16_t)g_hdr[3] << 8)
            );
            if (g_body_need > KD_MAX_BODY) {
                print_err_code(PROTO_DIAG, "LENGTH");
                rx_reset();
                break;
            }
            g_body_got = 0u;
            if (g_body_need == 0u) {
                g_crc_got = 0u;
                g_rx_state = RX_CRC;
            } else {
                g_rx_state = RX_BODY;
            }
        }
        break;

    case RX_BODY:
        g_body[g_body_got] = byte;
        ++g_body_got;
        if (g_body_got >= g_body_need) {
            g_crc_got = 0u;
            g_rx_state = RX_CRC;
        }
        break;

    case RX_CRC:
        g_crc_buf[g_crc_got] = byte;
        ++g_crc_got;
        if (g_crc_got >= KD_CRC_SIZE) {
            frame_complete();
        }
        break;

    default:
        rx_reset();
        break;
    }
}

#ifdef DIAG_TESTING
void diag_test_reset(void)
{
    rx_reset();
    g_test_output_length = 0u;
    g_test_output[0] = '\0';
    write_close();
}

const char *diag_test_output(void)
{
    return g_test_output;
}

size_t diag_test_output_length(void)
{
    return g_test_output_length;
}

void diag_test_feed_bytes(const uint8_t *data, size_t length)
{
    size_t i;
    for (i = 0u; i < length; ++i) {
        diag_receive_byte(data[i]);
    }
}
#endif
