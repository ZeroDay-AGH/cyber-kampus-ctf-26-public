/* AERO-03 — pollingowy TX UART1 na CMSDK APB UART (QEMU mps2-an385).
 *
 * Kanal supervisorowy: firmware wylacznie nadaje (TXEN); RX pozostaje
 * wylaczone. Ten sam uklad rejestrow co UART0.
 */
#include "platform.h"
#include "uart1.h"

#define UART1_BASE       0x40005000UL
#define UART_DATA        0x00u
#define UART_STATE       0x04u
#define UART_CTRL        0x08u
#define UART_BAUDDIV     0xE0u

#define UART_STATE_TXBF  (1u << 0)
#define UART_CTRL_TXEN   (1u << 0)
#define UART_BAUDDIV_VAL 16u

void uart1_init(void)
{
    AERO_MMIO32(UART1_BASE + UART_CTRL)    = 0u;
    AERO_MMIO32(UART1_BASE + UART_BAUDDIV) = UART_BAUDDIV_VAL;
    AERO_MMIO32(UART1_BASE + UART_CTRL)    = UART_CTRL_TXEN;
}

void uart1_write_byte(uint8_t b)
{
    while ((AERO_MMIO32(UART1_BASE + UART_STATE) & UART_STATE_TXBF) != 0u) {
        /* czekamy az bufor nadawczy bedzie pusty */
    }
    AERO_MMIO32(UART1_BASE + UART_DATA) = (uint32_t)b;
}

void uart1_puts(const char *s)
{
    while (*s != '\0') {
        uart1_write_byte((uint8_t)*s);
        ++s;
    }
}
