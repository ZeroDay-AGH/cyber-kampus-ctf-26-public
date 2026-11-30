/* AERO-03 — pollingowy TX UART1 (CMSDK APB UART, AN385): kanal
 * supervisorowy. Firmware wylacznie ZAPISUJE na ten kanal; odczytu nie ma.
 */
#ifndef AERO_UART1_H
#define AERO_UART1_H

#include <stdint.h>

void uart1_init(void);
void uart1_write_byte(uint8_t b);
void uart1_puts(const char *s);

#endif /* AERO_UART1_H */
