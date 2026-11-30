#include "uart.h"

#include <stdint.h>

#define UART0_BASE 0x40004000u
#define UART_DATA (*(volatile uint32_t *)(uintptr_t)(UART0_BASE + 0x000u))
#define UART_STATE (*(volatile uint32_t *)(uintptr_t)(UART0_BASE + 0x004u))
#define UART_CTRL (*(volatile uint32_t *)(uintptr_t)(UART0_BASE + 0x008u))
#define UART_INTSTATUS (*(volatile uint32_t *)(uintptr_t)(UART0_BASE + 0x00Cu))
#define UART_BAUDDIV (*(volatile uint32_t *)(uintptr_t)(UART0_BASE + 0x010u))

#define UART_STATE_TX_FULL 0x01u
#define UART_STATE_RX_FULL 0x02u

#define UART_CTRL_TX_EN 0x01u
#define UART_CTRL_RX_EN 0x02u
#define UART_CTRL_RX_IE 0x08u

/* INTSTATUS bits are write-1-to-clear (CMSDK APB UART). */
#define UART_INTSTATUS_RX 0x02u

/* NVIC ISER0 — enable external IRQ 0 (UART0 RX on mps2-an385). */
#define NVIC_ISER0 (*(volatile uint32_t *)(uintptr_t)0xE000E100u)

void uart_init(void)
{
    UART_BAUDDIV = 217u;
    /* RX interrupt lets uart_getc WFI instead of busy-spinning under QEMU. */
    UART_CTRL = UART_CTRL_TX_EN | UART_CTRL_RX_EN | UART_CTRL_RX_IE;
    NVIC_ISER0 = 1u << 0;
}

uint8_t uart_getc(void)
{
    while ((UART_STATE & UART_STATE_RX_FULL) == 0u) {
        __asm__ volatile ("wfi");
    }
    {
        const uint8_t byte = (uint8_t)(UART_DATA & 0xFFu);
        /*
         * Reading DATA clears RXFULL but leaves INTSTATUS.RX sticky. If that
         * bit stays set, QEMU treats WFI as a no-op (cpu_has_work) and the
         * host core spins at 100%.
         */
        UART_INTSTATUS = UART_INTSTATUS_RX;
        return byte;
    }
}

void uart_putc(char character)
{
    while ((UART_STATE & UART_STATE_TX_FULL) != 0u) {
    }
    UART_DATA = (uint32_t)(uint8_t)character;
}

void uart_write(const char *text)
{
    while (*text != '\0') {
        uart_putc(*text);
        ++text;
    }
}
