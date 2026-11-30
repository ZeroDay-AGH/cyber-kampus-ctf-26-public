#include "ltcp.h"
#include "protocol_internal.h"
#include "uart.h"

#include <stdbool.h>
#include <stdint.h>

volatile uint32_t startup_data_sentinel = 0x13579BDFu;
volatile uint32_t startup_bss_sentinel;

static bool startup_sentinels_valid(void)
{
    return (startup_data_sentinel == 0x13579BDFu)
        && (startup_bss_sentinel == 0u);
}

static void emit_hex_digit(uint8_t value)
{
    static const char digits[] = "0123456789ABCDEF";
    uart_putc(digits[value & 0x0Fu]);
}

static void emit_hex8(uint8_t value)
{
    emit_hex_digit((uint8_t)(value >> 4u));
    emit_hex_digit(value);
}

static void emit_hex32(uint32_t value)
{
    emit_hex8((uint8_t)(value >> 24u));
    emit_hex8((uint8_t)(value >> 16u));
    emit_hex8((uint8_t)(value >> 8u));
    emit_hex8((uint8_t)value);
}

void firmware_main(void) __attribute__((noreturn));

void firmware_main(void)
{
    uart_init();
    ltcp_init();

    if (!startup_sentinels_valid()) {
        for (;;) {
        }
    }

    uart_write("KESTREL-3 BACKUP OBC FSW=3.7 MODE=SAFE SEED=");
    emit_hex32(mission_configured_seed());
    uart_putc('\n');
    uart_write("LTCP/1 READY\n");

    for (;;) {
        ltcp_receive_byte(uart_getc());
    }
}
