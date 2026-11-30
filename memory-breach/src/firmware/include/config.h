/* AERO-03 — publiczna konfiguracja OBC AERO-CORE-03 (config.h). */
#ifndef AERO_CONFIG_H
#define AERO_CONFIG_H

#include <stdint.h>

/* Publiczny blob konfiguracji (ASCII, tresc jawna — patrz config.c). */
#define CONFIG_BLOB_LEN 125u
extern const char config_blob[CONFIG_BLOB_LEN + 1u];

/* Deterministyczne wartosci telemetryczne SYSTEM_STATUS. */
#define SYS_MODE_NOMINAL 0x02u  /* tryb NOMINAL */
#define SYS_POWER_PCT    88u    /* procenty */
#define SYS_TEMP_C       21     /* stopnie Celsjusza */

#endif /* AERO_CONFIG_H */
