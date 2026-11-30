/* AERO-02 — pollingowy UART0 na CMSDK APB UART (QEMU mps2-an385).
 *
 * Rejestry (CMSDK APB UART):
 *   DATA     @ +0x00 — odczyt: RX, zapis: TX
 *   STATE    @ +0x04 — bit0 TXBF (bufor TX pełny), bit1 RXBF (bajt RX dostępny)
 *   CTRL     @ +0x08 — bit0 TXEN, bit1 RXEN
 *   BAUDDIV  @ +0xE0 — dzielnik (QEMU wymaga != 0)
 *
 * Bez przerwań, bez FIFO, deterministycznie.
 */
#include "platform.h"
#include "uart.h"

#define UART0_BASE       0x40004000UL
#define UART_DATA        0x00u
#define UART_STATE       0x04u
#define UART_CTRL        0x08u
#define UART_BAUDDIV     0xE0u

#define UART_STATE_TXBF  (1u << 0)
#define UART_STATE_RXBF  (1u << 1)
#define UART_CTRL_TXEN   (1u << 0)
#define UART_CTRL_RXEN   (1u << 1)
#define UART_BAUDDIV_VAL 16u

void uart_init(void)
{
    AERO_MMIO32(UART0_BASE + UART_CTRL)    = 0u;
    AERO_MMIO32(UART0_BASE + UART_BAUDDIV) = UART_BAUDDIV_VAL;
    AERO_MMIO32(UART0_BASE + UART_CTRL)    = UART_CTRL_TXEN | UART_CTRL_RXEN;
}

uint8_t uart_read_byte_blocking(void)
{
    while ((AERO_MMIO32(UART0_BASE + UART_STATE) & UART_STATE_RXBF) == 0u) {
        /* czekamy az bufor odbiorczy nie bedzie pusty */
    }
    return (uint8_t)(AERO_MMIO32(UART0_BASE + UART_DATA) & 0xFFu);
}

void uart_write_byte(uint8_t b)
{
    while ((AERO_MMIO32(UART0_BASE + UART_STATE) & UART_STATE_TXBF) != 0u) {
        /* czekamy az bufor nadawczy bedzie pusty */
    }
    AERO_MMIO32(UART0_BASE + UART_DATA) = (uint32_t)b;
}

void uart_write(const uint8_t *buf, size_t len)
{
    size_t i;
    for (i = 0u; i < len; ++i) {
        uart_write_byte(buf[i]);
    }
}

void uart_write_string(const char *s)
{
    while (*s != '\0') {
        uart_write_byte((uint8_t)*s);
        ++s;
    }
}