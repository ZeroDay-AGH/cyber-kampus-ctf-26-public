#ifndef KESTREL_RECOVERY_UART_H
#define KESTREL_RECOVERY_UART_H

#include <stdint.h>

void uart_init(void);
uint8_t uart_getc(void);
void uart_putc(char character);
void uart_write(const char *text);

#endif
