#include "harness.h"

#include "protocol_internal.h"
#include "uart.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OUTPUT_CAPACITY 16384u

static char g_output[OUTPUT_CAPACITY];
static size_t g_output_length;
static uint32_t g_checks_run;

void uart_init(void)
{
}

uint8_t uart_getc(void)
{
    return 0u;
}

void uart_putc(char character)
{
    CHECK(g_output_length + 1u < OUTPUT_CAPACITY);
    g_output[g_output_length] = character;
    ++g_output_length;
    g_output[g_output_length] = '\0';
}

void uart_write(const char *text)
{
    while (*text != '\0') {
        uart_putc(*text);
        ++text;
    }
}

void harness_check(bool ok, const char *expression, const char *file, int line)
{
    ++g_checks_run;
    if (ok) {
        return;
    }
    (void)fprintf(stderr, "FAIL %s:%d: %s\n", file, line, expression);
    (void)fprintf(
        stderr,
        "UART (%zu bytes): %.*s\n",
        g_output_length,
        (int)g_output_length,
        g_output
    );
    exit(EXIT_FAILURE);
}

uint32_t harness_checks_run(void)
{
    return g_checks_run;
}

void harness_reset_output(void)
{
    g_output_length = 0u;
    g_output[0] = '\0';
}

const char *harness_output(void)
{
    return g_output;
}

size_t harness_output_length(void)
{
    return g_output_length;
}

void harness_expect_output(const char *expected)
{
    CHECK(strcmp(g_output, expected) == 0);
    harness_reset_output();
}

void harness_fresh(uint32_t seed)
{
    harness_reset_output();
    ltcp_test_initialize(seed, 0u, false, 0u, 0u);
}

void harness_feed(const uint8_t *bytes, size_t length)
{
    for (size_t index = 0u; index < length; ++index) {
        ltcp_receive_byte(bytes[index]);
    }
}

static uint16_t crc16(const uint8_t *data, size_t length)
{
    return ltcp_crc16_ccitt_false(data, (uint32_t)length);
}

size_t harness_make_frame(
    uint8_t *frame,
    uint8_t control,
    uint16_t apid,
    uint16_t sequence,
    uint8_t command,
    const uint8_t *payload,
    uint8_t payload_length
)
{
    const uint8_t body_length = (uint8_t)(payload_length + 1u);
    const size_t frame_length = (size_t)body_length + 10u;
    uint16_t crc;

    CHECK(frame_length <= FRAME_CAPACITY);
    frame[0] = 0xD3u;
    frame[1] = 0x91u;
    frame[2] = control;
    frame[3] = (uint8_t)(apid >> 8u);
    frame[4] = (uint8_t)apid;
    frame[5] = (uint8_t)sequence;
    frame[6] = (uint8_t)(sequence >> 8u);
    frame[7] = body_length;
    frame[8] = command;
    for (uint8_t index = 0u; index < payload_length; ++index) {
        frame[9u + index] = payload[index];
    }
    crc = crc16(&frame[2], (size_t)body_length + 6u);
    frame[8u + body_length] = (uint8_t)(crc >> 8u);
    frame[9u + body_length] = (uint8_t)crc;
    return frame_length;
}

size_t harness_make_diagnostic(uint8_t *frame, uint32_t seed, uint16_t sequence)
{
    uint32_t response = 0u;
    uint8_t payload[5];

    ltcp_derive_session(seed, sequence, &response);
    payload[0] = 0x07u;
    payload[1] = (uint8_t)response;
    payload[2] = (uint8_t)(response >> 8u);
    payload[3] = (uint8_t)(response >> 16u);
    payload[4] = (uint8_t)(response >> 24u);
    return harness_make_frame(
        frame, 0x10u, 0x0357u, sequence, 0xD7u, payload, 5u
    );
}
