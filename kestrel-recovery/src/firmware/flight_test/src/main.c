#include "boot_jump.h"
#include "crc32.h"
#include "flight_qspi.h"
#include "nor_map.h"
#include "print.h"
#include "uart.h"

#include <stddef.h>
#include <stdint.h>

/*
 * Organizer smoke payload: bare-metal Cortex-M image linked into the flight
 * slot. Signed so the recovery bootloader accepts it, then reads the isolated
 * QSPI recorder capsule, prints the incident FLAG line, and fail-softs into
 * diagnostic so the console session continues.
 */
void flight_main(void) __attribute__((noreturn));

#define PROTO_FLIGHT "K3FLIGHT/1"

static void return_to_diagnostic(void) __attribute__((noreturn));
static void return_to_diagnostic(void)
{
    print_ok(PROTO_FLIGHT);
    print_field("ACTION", "DIAGNOSTIC");
    print_end();
    boot_vector_table(DIAG_BASE);
}

static int find_flag_line(
    const uint8_t *payload,
    uint32_t length,
    const uint8_t **line_out,
    uint32_t *line_len_out
)
{
    uint32_t i;

    for (i = 0u; i + 5u <= length; ++i) {
        if (payload[i] == 'F'
            && payload[i + 1u] == 'L'
            && payload[i + 2u] == 'A'
            && payload[i + 3u] == 'G'
            && payload[i + 4u] == '=') {
            uint32_t end = i;
            while (end < length && payload[end] != '\n' && payload[end] != '\r') {
                end++;
            }
            *line_out = &payload[i];
            *line_len_out = end - i;
            return 0;
        }
    }
    return -1;
}

void flight_main(void)
{
    uint8_t capsule[512];
    uint32_t payload_len = 0u;
    const uint8_t *flag_line = NULL;
    uint32_t flag_len = 0u;
    uint32_t crc;
    int rc;

    uart_init();
    print_ok(PROTO_FLIGHT);
    print_field("MODE", "TEST");
    print_end();

    qspi_init();
    print_ok(PROTO_FLIGHT);
    print_field("CHECK", "QSPI");
    print_end();

    rc = qspi_load_capsule(capsule, sizeof(capsule), &payload_len);
    if (rc != 0) {
        print_fail(PROTO_FLIGHT);
        print_field("CHECK", "CAPSULE");
        print_field("CODE", "CAPSULE");
        print_end();
        return_to_diagnostic();
    }

    crc = crc32_ieee(capsule, (size_t)payload_len);
    print_ok(PROTO_FLIGHT);
    print_field("CHECK", "CAPSULE");
    print_field_u32("CAP_LEN", payload_len);
    print_field_hex32("CRC", crc);
    print_end();

    if (find_flag_line(capsule, payload_len, &flag_line, &flag_len) != 0
        || flag_len == 0u) {
        print_fail(PROTO_FLIGHT);
        print_field("CODE", "FLAG");
        print_end();
        return_to_diagnostic();
    }

    print_ok(PROTO_FLIGHT);
    uart_write(" ");


    char *message = "Flight image is now operational.";
    uart_write(message);
    uart_write("\n");
    /* flag_line already begins with the "FLAG=" marker located in the
     * capsule; print it verbatim so the console shows a single FLAG= line. */
    for (uint32_t i = 0u; i < flag_len; ++i) {
        uart_putc((char)flag_line[i]);
    }
    uart_write("\n");

    return_to_diagnostic();
}
