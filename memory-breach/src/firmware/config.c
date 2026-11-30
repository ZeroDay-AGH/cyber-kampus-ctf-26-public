/* AERO-03 — publiczny blob konfiguracji OBC AERO-CORE-03.
 *
 * Tresc calkowicie jawna (odczyt przez READ_CONFIGURATION): identyfikator
 * urzadzenia, wersja firmware, parametry orbitalne. Zadnych sekretow.
 */
#include "config.h"

const char config_blob[CONFIG_BLOB_LEN + 1u] =
    "AERO-CORE-03 OBC|FW 1.3.7|ORBIT LEO 547KM 97.6DEG"
    "|PERIOD 95.6MIN|ADCS 3-AXIS RW+MAG|COMMS UHF 437.5MHZ"
    "|LINK LTCP/1 115200 8N1";

/* kontrola zgodnosci dlugosci z naglowkiem */
typedef char config_blob_len_check[
    (sizeof(config_blob) == CONFIG_BLOB_LEN + 1u) ? 1 : -1];
