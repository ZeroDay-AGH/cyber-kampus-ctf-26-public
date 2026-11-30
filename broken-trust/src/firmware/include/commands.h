/* AERO-02 — komendy LTCP/1 modulu AERO-RELAY-02: ID, statusy, dispatcher. */
#ifndef AERO_COMMANDS_H
#define AERO_COMMANDS_H

#include <stdint.h>
#include "ltcp.h"

/* Command ID (32-bit, w ramce little-endian). Wszystkie komendy sa JAWNE. */
#define CMD_PING            0x00000001u
#define CMD_GET_INFO        0x00000002u
#define CMD_GET_TELEMETRY   0x00000003u
#define CMD_SESSION_OPEN    0x00000004u
#define CMD_SESSION_STATUS  0x00000005u
#define CMD_SESSION_CLOSE   0x00000006u
#define CMD_AUTH_BEGIN      0x00000007u
#define CMD_AUTH_CONFIRM    0x00000008u
#define CMD_SESSION_SUSPEND 0x00000009u
#define CMD_SESSION_RESUME  0x0000000Au
#define CMD_ARCHIVE_EXPORT  0x0000000Bu

/* Statusy odpowiedzi (pierwszy bajt payloadu odpowiedzi). */
#define ST_OK             0x00u
#define ST_ERR_UNKNOWN    0x01u
#define ST_ERR_BAD_LENGTH 0x02u
#define ST_ERR_BAD_STATE  0x03u
#define ST_ERR_INTERNAL   0x04u
#define ST_ERR_FORBIDDEN  0x05u

/* Dane identyfikacyjne urzadzenia (GET_INFO). */
#define DEVICE_NAME    "AERO-RELAY-02"
#define FW_VERSION_STR "2.0.0"

/* Odpowiedz komendy: data[0] = status, dalej opcjonalne dane. */
typedef struct {
    uint8_t  data[LTCP_MAX_PAYLOAD];
    uint16_t len;
} response_t;

typedef int (*command_handler_t)(const uint8_t *payload,
                                  uint16_t payload_len,
                                  response_t *response);

typedef struct {
    uint32_t command_id;
    command_handler_t handler;
} command_entry_t;

/* Inicjalizacja stanu urzadzenia (wywolywana raz po resecie). */
void commands_init(void);

/* Wyszukuje komende i wypelnia odpowiedz (data[0] = status). */
void commands_dispatch(const ltcp_frame_t *req, response_t *resp);

/* Statystyki dla GET_TELEMETRY. */
void commands_note_rx_frame(uint32_t frame_len);
void commands_note_rx_error(void);
void commands_note_tx_frame(void);
void commands_note_session_opened(void);

#endif /* AERO_COMMANDS_H */
