#include "diag_flash.h"

#include "boot_jump.h"
#include "nor_map.h"

#include <stddef.h>
#include <stdint.h>

#ifdef DIAG_TESTING
#include <string.h>
#else
#include "kstring.h"
#endif

#ifdef DIAG_TESTING
static uint8_t g_test_nor[NOR_IMAGE_SIZE];
static bool g_reboot_requested;

void diag_test_nor_reset(void)
{
    (void)memset(g_test_nor, 0, sizeof(g_test_nor));
    g_reboot_requested = false;
}

uint8_t *diag_test_nor(void)
{
    return g_test_nor;
}

size_t diag_test_nor_size(void)
{
    return sizeof(g_test_nor);
}

bool diag_test_reboot_requested(void)
{
    return g_reboot_requested;
}

void diag_test_clear_reboot(void)
{
    g_reboot_requested = false;
}

static uint8_t *nor_at(uint32_t addr)
{
    if (addr >= NOR_IMAGE_SIZE) {
        return NULL;
    }
    return &g_test_nor[addr];
}
#else
static uint8_t *nor_at(uint32_t addr)
{
    if (addr >= NOR_IMAGE_SIZE) {
        return NULL;
    }
    return (uint8_t *)(uintptr_t)addr;
}
#endif

bool diag_meta_read(nor_meta_t *out)
{
    const uint8_t *ptr = nor_at(META_BASE);
    if (ptr == NULL || out == NULL) {
        return false;
    }
    (void)memcpy(out, ptr, sizeof(*out));
    if (out->magic != K3_MAGIC_MD) {
        return false;
    }
    if (out->active_bank > 1u) {
        return false;
    }
    return true;
}

uint32_t diag_active_bank(void)
{
    nor_meta_t meta;
    if (!diag_meta_read(&meta)) {
        return 0u;
    }
    return meta.active_bank;
}

bool diag_overlaps_bootloader(uint32_t offset, uint32_t length)
{
    const uint32_t bl_lo = BANK_A_BASE;
    const uint32_t bl_hi = BANK_B_BASE + BANK_SIZE;
    uint32_t end;

    if (length == 0u) {
        return false;
    }
    end = offset + length;
    if (end < offset) {
        return true; /* overflow → treat as unsafe */
    }
    return (offset < bl_hi) && (end > bl_lo);
}

static bool range_ok(uint32_t offset, uint32_t length)
{
    uint32_t end;
    if (length == 0u) {
        return false;
    }
    end = offset + length;
    if (end < offset || end > NOR_IMAGE_SIZE) {
        return false;
    }
    return true;
}

static bool wholly_within(
    uint32_t offset,
    uint32_t length,
    uint32_t base,
    uint32_t size
)
{
    const uint32_t end = offset + length;
    const uint32_t hi = base + size;
    return (offset >= base) && (end >= offset) && (end <= hi);
}

/*
 * Diagnostic READ is guest SPI-NOR maintenance only (meta / banks / flight).
 * External recorder (SSI/QSPI) and peripheral MMIO are not on this path —
 * there is no SPI driver here and addresses outside the NOR window fail
 * range_ok before any dereference.
 */
static bool read_region_allowed(uint32_t offset, uint32_t length)
{
    return wholly_within(offset, length, META_BASE, META_SIZE)
        || wholly_within(offset, length, BANK_A_BASE, BANK_SIZE)
        || wholly_within(offset, length, BANK_B_BASE, BANK_SIZE)
        || wholly_within(offset, length, FLIGHT_BASE, FLIGHT_SIZE);
}

static bool overlaps_region(
    uint32_t offset,
    uint32_t length,
    uint32_t base,
    uint32_t size
)
{
    const uint32_t end = offset + length;
    const uint32_t hi = base + size;
    return (offset < hi) && (end > base);
}

diag_flash_status_t diag_eeprom_read(
    uint32_t offset,
    uint8_t *out,
    size_t length
)
{
    const uint8_t *src;

    if (out == NULL || length == 0u || length > DIAG_READ_MAX_BYTES) {
        return DIAG_FLASH_ERR_ARG;
    }
    if (!range_ok(offset, (uint32_t)length)) {
        return DIAG_FLASH_ERR_RANGE;
    }
    if (!read_region_allowed(offset, (uint32_t)length)) {
        return DIAG_FLASH_ERR_POLICY;
    }

    src = nor_at(offset);
    if (src == NULL) {
        return DIAG_FLASH_ERR_RANGE;
    }
    (void)memcpy(out, src, length);
    return DIAG_FLASH_OK;
}

diag_flash_status_t diag_eeprom_validate_open(const eeprom_hdr_t *hdr)
{
    if (hdr == NULL) {
        return DIAG_FLASH_ERR_ARG;
    }
    if (hdr->length == 0u || hdr->length > FLIGHT_SIZE) {
        return DIAG_FLASH_ERR_LENGTH;
    }
    /*
     * Intended: reject windows that do not fit in the flight slot.
     * Bug: unsigned subtraction underflows when offset > FLIGHT_SIZE, so
     * large "relative" offsets that wrap FLIGHT_BASE+offset into lower NOR
     * still pass this check.
     */
    if (hdr->length > (FLIGHT_SIZE - hdr->offset)) {
        return DIAG_FLASH_ERR_RANGE;
    }
    return DIAG_FLASH_OK;
}

diag_flash_status_t diag_eeprom_resolve_dest(
    const eeprom_hdr_t *hdr,
    uint32_t *base_out,
    uint32_t *cap_out
)
{
    uint32_t active;
    uint32_t base;
    uint32_t cap;

    if (hdr == NULL || base_out == NULL || cap_out == NULL) {
        return DIAG_FLASH_ERR_ARG;
    }

    cap = hdr->length;
    if (cap == 0u) {
        return DIAG_FLASH_ERR_LENGTH;
    }

    /* uint32 wrap: offset near 2^32 lands below FLIGHT_BASE. */
    base = FLIGHT_BASE + hdr->offset;
    if (!range_ok(base, cap)) {
        return DIAG_FLASH_ERR_RANGE;
    }
    if (overlaps_region(base, cap, MASKROM_BASE, MASKROM_SIZE)
        || overlaps_region(base, cap, DIAG_BASE, DIAG_SIZE)) {
        return DIAG_FLASH_ERR_POLICY;
    }
    /* Active recovery bank stays immutable while diagnostic runs. */
    active = diag_active_bank();
    if (active == 0u
        && overlaps_region(base, cap, BANK_A_BASE, BANK_SIZE)) {
        return DIAG_FLASH_ERR_POLICY;
    }
    if (active == 1u
        && overlaps_region(base, cap, BANK_B_BASE, BANK_SIZE)) {
        return DIAG_FLASH_ERR_POLICY;
    }

    *base_out = base;
    *cap_out = cap;
    return DIAG_FLASH_OK;
}

diag_flash_status_t diag_nor_write(
    uint32_t base,
    uint32_t offset,
    const uint8_t *data,
    size_t length,
    uint32_t cap
)
{
    uint8_t *dst;
    uint32_t end;

    if (data == NULL || length == 0u) {
        return DIAG_FLASH_ERR_ARG;
    }
    if (offset > cap || length > (size_t)(cap - offset)) {
        return DIAG_FLASH_ERR_RANGE;
    }
    end = base + offset + (uint32_t)length;
    if (end < base || end > NOR_IMAGE_SIZE) {
        return DIAG_FLASH_ERR_RANGE;
    }

    dst = nor_at(base + offset);
    if (dst == NULL) {
        return DIAG_FLASH_ERR_RANGE;
    }
    (void)memcpy(dst, data, length);
    return DIAG_FLASH_OK;
}

void diag_system_reset(void)
{
#ifdef DIAG_TESTING
    g_reboot_requested = true;
#else
    /*
     * Do not use AIRCR SYSRESETREQ: QEMU's -device loader reloads nor.bin on
     * system reset and would wipe diagnostic NOR writes. Jump the Mask-ROM
     * vector table instead so the RAM-backed NOR window persists.
     *
     * Mask IRQs and clear sticky UART RX status first: after a long
     * eeprom-write session the NVIC/UART0 path can leave WFI/IRQ state that
     * prevents the next image from printing on the same TCP UART.
     */
    {
        volatile uint32_t *uart_ctrl =
            (volatile uint32_t *)(uintptr_t)0x40004008u;
        volatile uint32_t *uart_intstatus =
            (volatile uint32_t *)(uintptr_t)0x4000400Cu;
        volatile uint32_t *nvic_icer0 =
            (volatile uint32_t *)(uintptr_t)0xE000E180u;

        __asm__ volatile ("cpsid i" ::: "memory");
        *nvic_icer0 = 1u << 0;          /* disable UART0 IRQ */
        *uart_ctrl = 0x01u;             /* TX only */
        *uart_intstatus = 0x03u;        /* W1C TX/RX sticky */
    }

    /*
     * Restore the interrupt state we just clobbered.
     *
     * "cpsid i" sets PRIMASK, which globally masks every exception. A
     * branch (unlike a real reset) preserves PRIMASK, so the Mask-ROM we
     * are about to enter would run with interrupts masked for good. The
     * Mask-ROM re-enables UART0 in NVIC but cannot unmask it globally,
     * so the RX interrupt that is supposed to wake "wfi" in uart_getc
     * never fires. QEMU's TCG then sees a permanently "busy" CPU and
     * spins the host core at 100% CPU for the rest of the session.
     *
     * Clear PRIMASK before the jump so the next image starts with
     * interrupts enabled, exactly like a real system reset would.
     */
    __asm__ volatile ("cpsie i" ::: "memory");

    boot_vector_table(MASKROM_BASE);
#endif
}
