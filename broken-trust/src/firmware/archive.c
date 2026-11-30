/* AERO-02 — tresc Blackbox Archive (archive.c).
 *
 * Publiczny, deterministyczny zapis misji modulu AERO-RELAY-02. Identyczny
 * w kopii lokalnej uczestnika i na instancji organizatora — nie zawiera
 * flagi ani zadnej tresci chronionej; pelna zawartosc jest widoczna dla
 * kazdego, kto wykona eksport. Dokladnie 192 bajtow (tekst + wypelnienie 0).
 */
#include <stdint.h>
#include "archive.h"

const uint8_t archive_blob[ARCHIVE_BLOB_LEN] = {
    65, 69, 82, 79, 45, 82, 69, 76, 65, 89, 45, 48, 50, 32, 66, 76,
    65, 67, 75, 66, 79, 88, 32, 65, 82, 67, 72, 73, 86, 69, 32, 118,
    49, 13, 10, 77, 48, 49, 32, 76, 73, 78, 75, 32, 69, 83, 84, 65,
    66, 76, 73, 83, 72, 69, 68, 32, 79, 82, 66, 73, 84, 45, 52, 49,
    55, 13, 10, 77, 48, 50, 32, 72, 65, 78, 68, 79, 86, 69, 82, 32,
    71, 83, 45, 75, 82, 65, 75, 79, 87, 32, 79, 75, 13, 10, 77, 48,
    51, 32, 84, 72, 69, 82, 77, 65, 76, 32, 78, 79, 77, 73, 78, 65,
    76, 32, 50, 55, 49, 75, 13, 10, 77, 48, 52, 32, 66, 73, 84, 32,
    69, 82, 82, 79, 82, 32, 82, 65, 84, 69, 32, 49, 69, 45, 54, 13,
    10, 77, 48, 53, 32, 80, 79, 87, 69, 82, 32, 66, 85, 83, 32, 57,
    56, 32, 80, 67, 84, 13, 10, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
};
