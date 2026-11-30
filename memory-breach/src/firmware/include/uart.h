/* AERO-03 — pollingowy UART0 (CMSDK APB UART, AN385): kanal uczestnika. */
#ifndef AERO_UART_H
#define AERO_UART_H

#include <stdint.h>
#include <stddef.h>

void uart0_init(void);
uint8_t uart0_read_byte_blocking(void);
void uart0_write_byte(uint8_t b);
void uart0_write(const uint8_t *buf, size_t len);
void uart0_puts(const char *s);

#endif /* AERO_UART_H */
