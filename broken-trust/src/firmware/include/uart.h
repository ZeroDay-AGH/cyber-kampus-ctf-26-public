/* AERO-02 — pollingowy UART0 (CMSDK APB UART, AN385). */
#ifndef AERO_UART_H
#define AERO_UART_H

#include <stdint.h>
#include <stddef.h>

void uart_init(void);
uint8_t uart_read_byte_blocking(void);
void uart_write_byte(uint8_t b);
void uart_write(const uint8_t *buf, size_t len);
void uart_write_string(const char *s);

#endif /* AERO_UART_H */