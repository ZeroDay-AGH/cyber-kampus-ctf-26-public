#ifndef FIRMWARE_TEST_HARNESS_H
#define FIRMWARE_TEST_HARNESS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

void harness_check(bool ok, const char *expression, const char *file, int line);
uint32_t harness_checks_run(void);
void harness_expect_contains(const char *needle);

#define CHECK(expression) \
    harness_check((expression), #expression, __FILE__, __LINE__)

#endif
