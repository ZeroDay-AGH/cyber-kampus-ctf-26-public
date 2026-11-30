#ifndef KESTREL_NOR_MAP_H
#define KESTREL_NOR_MAP_H

#include <stdint.h>

/*
 * Guest NOR layout inside the mps2-an385 code window (writable RAM-backed).
 *
 * Recovery banks are intentionally large: stage-1 carries real Ed25519 verify
 * (Monocypher) plus room for FIT/ITB parsing and future maintenance paths.
 *
 * External flight-data recorder is not part of this map. Boot firmware may
 * only observe a fitted flag in meta; addressing lives in the rescue image.
 */

#define NOR_BASE           0x00000000u

#define MASKROM_BASE       0x00000000u
#define MASKROM_SIZE       0x00004000u /* 16 KiB */

#define META_BASE          0x00004000u
#define META_SIZE          0x00001000u /* 4 KiB */

#define BANK_A_BASE        0x00010000u
#define BANK_SIZE          0x00040000u /* 256 KiB each */
#define BANK_B_BASE        (BANK_A_BASE + BANK_SIZE) /* 0x00050000 */

#define DIAG_BASE          (BANK_B_BASE + BANK_SIZE) /* 0x00090000 */
#define DIAG_SIZE          0x00020000u /* 128 KiB */

#define FLIGHT_BASE        (DIAG_BASE + DIAG_SIZE) /* 0x000B0000 */
#define FLIGHT_SIZE        0x00080000u /* 512 KiB */

#define NOR_IMAGE_SIZE     (FLIGHT_BASE + FLIGHT_SIZE) /* 0x00130000 */

/*
 * Recovery bootloader is validated in flash, then copied here to run.
 * Window matches BANK_SIZE so a full bank payload can be staged.
 */
#define BL_LOAD_BASE       0x20004000u
#define BL_LOAD_MAX        BANK_SIZE /* 256 KiB */

#define SRAM_BASE          0x20000000u
#define SRAM_SIZE          0x00400000u

/* Diagnostic .data/.bss live above the BL load window. */
#define DIAG_SRAM_BASE     0x20050000u
#define DIAG_SRAM_SIZE     0x00010000u /* 64 KiB */

#endif
