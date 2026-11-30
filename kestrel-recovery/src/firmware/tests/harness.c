#include "harness.h"

#include "diag.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t g_checks_run;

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
        diag_test_output_length(),
        (int)diag_test_output_length(),
        diag_test_output()
    );
    exit(EXIT_FAILURE);
}

uint32_t harness_checks_run(void)
{
    return g_checks_run;
}

void harness_expect_contains(const char *needle)
{
    CHECK(strstr(diag_test_output(), needle) != NULL);
}
