#include "diag.h"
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

void firmware_main(void) __attribute__((noreturn));

void firmware_main(void)
{
    uart_init();
    diag_init();

    if (!startup_sentinels_valid()) {
        for (;;) {
        }
    }

    diag_emit_banner();

    for (;;) {
        diag_receive_byte(uart_getc());
    }
}
