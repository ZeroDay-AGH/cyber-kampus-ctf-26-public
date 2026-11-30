/* AERO-03 — komendy LTCP/1 komputera AERO-CORE-03.
 *
 * Wszystkie komendy sa JAWNE i udokumentowane uczestnikom (README paczki).
 * Dispatcher jest statyczna tablica par (command_id, handler).
 */
#ifndef AERO_COMMANDS_H
#define AERO_COMMANDS_H

#include <stdint.h>
#include "ltcp.h"

/* Command ID (dokladnie te 5 — zadnych ukrytych). */
#define CMD_PING                   0x00000001u
#define CMD_SYSTEM_STATUS          0x00000002u
#define CMD_READ_CONFIGURATION     0x00000003u
#define CMD_UPLOAD_MISSION_PROFILE 0x00000004u
#define CMD_SCUTTLE                0x00000005u

/* Statusy odpowiedzi (pierwszy bajt payloadu odpowiedzi). */
#define ST_OK             0x00u
#define ST_ERR_UNKNOWN    0x01u
#define ST_ERR_BAD_LENGTH 0x02u
#define ST_ERR_BAD_STATE  0x03u
#define ST_ERR_INTERNAL   0x04u
#define ST_ERR_FORBIDDEN  0x05u

/* Bufor odpowiedzi handlera (bez alokacji, deterministycznie). */
typedef struct {
    uint8_t  data[LTCP_MAX_PAYLOAD];
    uint16_t len;
} response_t;

typedef int (*command_handler_t)(const uint8_t *payload, uint16_t payload_len,
                                 response_t *response);

typedef struct {
    uint32_t command_id;
    command_handler_t handler;
} command_entry_t;

void commands_init(void);
void commands_note_rx_frame(void);
void commands_note_rx_error(void);
void commands_note_tx_frame(void);
void commands_dispatch(const ltcp_frame_t *req, response_t *resp);

#endif /* AERO_COMMANDS_H */
