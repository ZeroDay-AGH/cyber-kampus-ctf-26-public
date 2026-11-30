#ifndef FIRMWARE_TEST_HARNESS_H
#define FIRMWARE_TEST_HARNESS_H

#include "ltcp.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define FRAME_CAPACITY 27u

void harness_reset_output(void);
const char *harness_output(void);
size_t harness_output_length(void);
void harness_expect_output(const char *expected);
void harness_fresh(uint32_t seed);
void harness_feed(const uint8_t *bytes, size_t length);
size_t harness_make_frame(
    uint8_t *frame,
    uint8_t control,
    uint16_t apid,
    uint16_t sequence,
    uint8_t command,
    const uint8_t *payload,
    uint8_t payload_length
);
size_t harness_make_diagnostic(uint8_t *frame, uint32_t seed, uint16_t sequence);
void harness_check(bool ok, const char *expression, const char *file, int line);
uint32_t harness_checks_run(void);

#define CHECK(expression) \
    harness_check((expression), #expression, __FILE__, __LINE__)

#endif
