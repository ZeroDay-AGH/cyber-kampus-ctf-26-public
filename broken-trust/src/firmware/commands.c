/* AERO-02 — dispatcher komend LTCP/1 + handlery modulu AERO-RELAY-02.
 *
 * Dispatcher jest statyczna tablica par (command_id, handler) — po stripie
 * widoczna w binarce jako tablica 32-bitowych ID i wskaznikow funkcji.
 * Wszystkie komendy sa udokumentowane uczestnikowi; tablica nie zawiera
 * zadnych dodatkowych wpisow.
 */
#include <stdint.h>
#include "ltcp.h"
#include "commands.h"
#include "session.h"
#include "archive.h"

/* --- statystyki (deterministyczne, bez zegara) --- */
static uint32_t m_rx_frames;
static uint32_t m_rx_bytes;
static uint32_t m_rx_errors;
static uint32_t m_tx_frames;
static uint32_t m_sessions_opened;

void commands_note_rx_frame(uint32_t frame_len)
{
    m_rx_frames++;
    m_rx_bytes += frame_len;
}

void commands_note_rx_error(void)
{
    m_rx_errors++;
}

void commands_note_tx_frame(void)
{
    m_tx_frames++;
}

void commands_note_session_opened(void)
{
    m_sessions_opened++;
}

void commands_init(void)
{
    m_rx_frames = 0u;
    m_rx_bytes = 0u;
    m_rx_errors = 0u;
    m_tx_frames = 0u;
    m_sessions_opened = 0u;
    session_reset();
}

/* --- pomocnicze wypelniacze odpowiedzi --- */
static void put_u8(response_t *r, uint8_t v)
{
    if (r->len < LTCP_MAX_PAYLOAD) {
        r->data[r->len] = v;
        r->len++;
    }
}

static void put_u32_le(response_t *r, uint32_t v)
{
    put_u8(r, (uint8_t)(v & 0xFFu));
    put_u8(r, (uint8_t)((v >> 8) & 0xFFu));
    put_u8(r, (uint8_t)((v >> 16) & 0xFFu));
    put_u8(r, (uint8_t)((v >> 24) & 0xFFu));
}

static void put_u16_le(response_t *r, uint16_t v)
{
    put_u8(r, (uint8_t)(v & 0xFFu));
    put_u8(r, (uint8_t)((v >> 8) & 0xFFu));
}

static void put_text(response_t *r, const char *s)
{
    while (*s != '\0') {
        put_u8(r, (uint8_t)*s);
        ++s;
    }
}

static void put_bytes(response_t *r, const uint8_t *src, uint16_t n)
{
    uint16_t i;
    for (i = 0u; i < n; ++i) {
        put_u8(r, src[i]);
    }
}

static void resp_begin(response_t *r, uint8_t status)
{
    r->len = 0u;
    put_u8(r, status);
}

static uint32_t rd_u32_le(const uint8_t *p)
{
    return (uint32_t)p[0]
         | ((uint32_t)p[1] << 8)
         | ((uint32_t)p[2] << 16)
         | ((uint32_t)p[3] << 24);
}

/* --- handlery komend --- */

static int handle_ping(const uint8_t *payload, uint16_t payload_len,
                       response_t *response)
{
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_text(response, "PONG");
    return 0;
}

static int handle_get_info(const uint8_t *payload, uint16_t payload_len,
                           response_t *response)
{
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_text(response, DEVICE_NAME " " FW_VERSION_STR);
    return 0;
}

static int handle_get_telemetry(const uint8_t *payload,
                                uint16_t payload_len,
                                response_t *response)
{
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_u32_le(response, m_rx_frames);
    put_u32_le(response, m_tx_frames);
    put_u32_le(response, m_rx_errors);
    put_u32_le(response, m_sessions_opened);
    return 0;
}

static int handle_session_open(const uint8_t *payload, uint16_t payload_len,
                               response_t *response)
{
    (void)payload;
    uint8_t res;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    res = session_open();
    if (res != SESSRES_OK) {
        resp_begin(response, res);
        return 0;
    }
    commands_note_session_opened();
    resp_begin(response, ST_OK);
    put_u32_le(response, session_current()->id);
    put_u8(response, session_current()->role_granted);
    return 0;
}

static int handle_session_status(const uint8_t *payload,
                                 uint16_t payload_len,
                                 response_t *response)
{
    (void)payload;
    const session_t *s;
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    s = session_visible();
    resp_begin(response, ST_OK);
    put_u8(response, s->state);
    put_u32_le(response, s->id);
    put_u8(response, s->role_requested);
    put_u8(response, s->role_granted);
    put_u8(response, s->auth_status);
    return 0;
}

static int handle_session_close(const uint8_t *payload,
                                uint16_t payload_len,
                                response_t *response)
{
    (void)payload;
    uint8_t res;
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    res = session_close();
    resp_begin(response, res);
    return 0;
}

static int handle_auth_begin(const uint8_t *payload, uint16_t payload_len,
                             response_t *response)
{
    uint8_t res;
    if (payload_len != 1u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    res = session_auth_begin(payload[0]);
    if (res != SESSRES_OK) {
        resp_begin(response, res);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_u8(response, session_current()->role_requested);
    put_u8(response, session_current()->auth_status);
    return 0;
}

static int handle_auth_confirm(const uint8_t *payload, uint16_t payload_len,
                               response_t *response)
{
    (void)payload;
    if (payload_len > 32u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    (void)session_auth_confirm();
    resp_begin(response, ST_ERR_BAD_STATE);
    put_text(response, "GROUND SEGMENT COUNTERSIGN REQUIRED");
    return 0;
}

static int handle_session_suspend(const uint8_t *payload,
                                  uint16_t payload_len,
                                  response_t *response)
{
    (void)payload;
    uint8_t res;
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    res = session_suspend();
    if (res != SESSRES_OK) {
        resp_begin(response, res);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_u32_le(response, session_snapshot()->id);
    put_u8(response, session_snapshot()->state);
    return 0;
}

static int handle_session_resume(const uint8_t *payload,
                                 uint16_t payload_len,
                                 response_t *response)
{
    uint8_t res;
    if (payload_len != 4u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    res = session_resume(rd_u32_le(payload));
    if (res != SESSRES_OK) {
        resp_begin(response, res);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_u8(response, session_current()->state);
    put_u8(response, session_current()->role_requested);
    put_u8(response, session_current()->role_granted);
    put_u8(response, session_current()->auth_status);
    return 0;
}

static int handle_archive_export(const uint8_t *payload,
                                 uint16_t payload_len,
                                 response_t *response)
{
    (void)payload;
    uint8_t res;
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    res = session_export_allowed();
    if (res != SESSRES_OK) {
        resp_begin(response, res);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_u16_le(response, (uint16_t)ARCHIVE_BLOB_LEN);
    put_bytes(response, archive_blob, (uint16_t)ARCHIVE_BLOB_LEN);
    return 0;
}

/* --- dispatcher: statyczna tablica par (ID, handler) --- */
static const command_entry_t command_table[] = {
    { CMD_PING,            handle_ping },
    { CMD_GET_INFO,        handle_get_info },
    { CMD_GET_TELEMETRY,   handle_get_telemetry },
    { CMD_SESSION_OPEN,    handle_session_open },
    { CMD_SESSION_STATUS,  handle_session_status },
    { CMD_SESSION_CLOSE,   handle_session_close },
    { CMD_AUTH_BEGIN,      handle_auth_begin },
    { CMD_AUTH_CONFIRM,    handle_auth_confirm },
    { CMD_SESSION_SUSPEND, handle_session_suspend },
    { CMD_SESSION_RESUME,  handle_session_resume },
    { CMD_ARCHIVE_EXPORT,  handle_archive_export },
};

#define COMMAND_COUNT (sizeof(command_table) / sizeof(command_table[0]))

void commands_dispatch(const ltcp_frame_t *req, response_t *resp)
{
    size_t i;

    for (i = 0u; i < COMMAND_COUNT; ++i) {
        if (command_table[i].command_id == req->command_id) {
            (void)command_table[i].handler(req->payload,
                                           req->payload_len, resp);
            return;
        }
    }
    /* nieznana komenda */
    resp->len = 1u;
    resp->data[0] = ST_ERR_UNKNOWN;
}


