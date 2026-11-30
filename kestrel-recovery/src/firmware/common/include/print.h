#ifndef KESTREL_PRINT_H
#define KESTREL_PRINT_H

#include <stdint.h>

/*
 * Challenge-1-style UART status lines:
 *   K3BOOT/1 OK STAGE=... CHECK=...
 *   K3BOOT/1 FAIL STAGE=... CODE=...
 *   K3DIAG/1 ERR CODE=...
 */

#define PROTO_BOOT "K3BOOT/1"
#define PROTO_DIAG "K3DIAG/1"

void print_hex8(uint8_t value);
void print_hex16(uint16_t value);
void print_hex32(uint32_t value);

void print_ok(const char *proto);
void print_fail(const char *proto);
void print_err(const char *proto);

void print_field(const char *key, const char *value);
void print_field_hex32(const char *key, uint32_t value);
void print_field_u32(const char *key, uint32_t value);
void print_end(void);

/* Common composed lines */
void print_ok_check(const char *proto, const char *stage, const char *check);
void print_ok_check_data(
    const char *proto,
    const char *stage,
    const char *check,
    const char *data
);
void print_fail_code(const char *proto, const char *stage, const char *code);
void print_err_code(const char *proto, const char *code);
void print_ready(const char *proto);

#endif
