#ifndef KESTREL_RECOVERY_DIAG_H
#define KESTREL_RECOVERY_DIAG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "diag_protocol.h"

void diag_init(void);
void diag_emit_banner(void);
void diag_receive_byte(uint8_t byte);

#ifdef DIAG_TESTING
void diag_test_reset(void);
const char *diag_test_output(void);
size_t diag_test_output_length(void);
void diag_test_feed_bytes(const uint8_t *data, size_t length);
#endif

#endif
