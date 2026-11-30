#include "print.h"
#include "uart.h"

#include <stdint.h>

static void emit_hex_digit(uint8_t value)
{
    static const char digits[] = "0123456789ABCDEF";
    uart_putc(digits[value & 0x0Fu]);
}

void print_hex8(uint8_t value)
{
    emit_hex_digit((uint8_t)(value >> 4u));
    emit_hex_digit(value);
}

void print_hex16(uint16_t value)
{
    print_hex8((uint8_t)(value >> 8u));
    print_hex8((uint8_t)value);
}

void print_hex32(uint32_t value)
{
    print_hex16((uint16_t)(value >> 16u));
    print_hex16((uint16_t)value);
}

void print_ok(const char *proto)
{
    uart_write(proto);
    uart_write(" OK");
}

void print_fail(const char *proto)
{
    uart_write(proto);
    uart_write(" FAIL");
}

void print_err(const char *proto)
{
    uart_write(proto);
    uart_write(" ERR");
}

void print_field(const char *key, const char *value)
{
    uart_putc(' ');
    uart_write(key);
    uart_putc('=');
    uart_write(value);
}

void print_field_hex32(const char *key, uint32_t value)
{
    uart_putc(' ');
    uart_write(key);
    uart_putc('=');
    print_hex32(value);
}

void print_field_u32(const char *key, uint32_t value)
{
    uart_putc(' ');
    uart_write(key);
    uart_putc('=');
    if (value == 0u) {
        uart_putc('0');
        return;
    }
    char buf[11];
    uint32_t i = 0u;
    while (value > 0u && i < sizeof(buf)) {
        buf[i] = (char)('0' + (value % 10u));
        value /= 10u;
        ++i;
    }
    while (i > 0u) {
        --i;
        uart_putc(buf[i]);
    }
}

void print_end(void)
{
    uart_putc('\n');
}

void print_ok_check(const char *proto, const char *stage, const char *check)
{
    print_ok(proto);
    print_field("STAGE", stage);
    print_field("CHECK", check);
    print_end();
}

void print_ok_check_data(
    const char *proto,
    const char *stage,
    const char *check,
    const char *data
)
{
    print_ok(proto);
    print_field("STAGE", stage);
    print_field("CHECK", check);
    print_field("DATA", data);
    print_end();
}

void print_fail_code(const char *proto, const char *stage, const char *code)
{
    print_fail(proto);
    print_field("STAGE", stage);
    print_field("CODE", code);
    print_end();
}

void print_err_code(const char *proto, const char *code)
{
    print_err(proto);
    print_field("CODE", code);
    print_end();
}

void print_ready(const char *proto)
{
    uart_write(proto);
    uart_write(" READY");
    print_end();
}
