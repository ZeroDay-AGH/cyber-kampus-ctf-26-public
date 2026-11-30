/* AERO-03 — dispatcher komend LTCP/1 + handlery OBC AERO-CORE-03.
 *
 * Dispatcher jest statyczna tablica par (command_id, handler) — po stripie
 * widoczna w binarce jako tablica 32-bitowych ID i wskaznikow funkcji.
 * Wszystkie komendy sa udokumentowane uczestnikowi; tablica nie zawiera
 * zadnych dodatkowych wpisow.
 */
#include <stdint.h>
#include "ltcp.h"
#include "commands.h"
#include "config.h"
#include "scuttle.h"

/* pojemnosc bufora profilu misji (bajty) */
#define MISSION_PROFILE_SIZE 64u

/* --- statystyki (deterministyczne, bez zegara) --- */
static uint32_t m_rx_frames;
static uint32_t m_rx_errors;
static uint32_t m_tx_frames;
static uint32_t m_profiles_uploaded;

void commands_note_rx_frame(void)
{
    m_rx_frames++;
}

void commands_note_rx_error(void)
{
    m_rx_errors++;
}

void commands_note_tx_frame(void)
{
    m_tx_frames++;
}

void commands_init(void)
{
    m_rx_frames = 0u;
    m_rx_errors = 0u;
    m_tx_frames = 0u;
    m_profiles_uploaded = 0u;
}

/* --- pomocnicze wypelniacze odpowiedzi --- */
static void put_u8(response_t *r, uint8_t v)
{
    if (r->len < LTCP_MAX_PAYLOAD) {
        r->data[r->len] = v;
        r->len++;
    }
}

static void put_u16_le(response_t *r, uint16_t v)
{
    put_u8(r, (uint8_t)(v & 0xFFu));
    put_u8(r, (uint8_t)((v >> 8) & 0xFFu));
}

static void put_u32_le(response_t *r, uint32_t v)
{
    put_u8(r, (uint8_t)(v & 0xFFu));
    put_u8(r, (uint8_t)((v >> 8) & 0xFFu));
    put_u8(r, (uint8_t)((v >> 16) & 0xFFu));
    put_u8(r, (uint8_t)((v >> 24) & 0xFFu));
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

static int handle_system_status(const uint8_t *payload, uint16_t payload_len,
                                response_t *response)
{
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_u8(response, (uint8_t)SYS_MODE_NOMINAL);
    put_u16_le(response, (uint16_t)SYS_POWER_PCT);
    put_u16_le(response, (uint16_t)(int16_t)SYS_TEMP_C);
    put_u32_le(response, m_rx_frames);
    put_u32_le(response, m_tx_frames);
    put_u32_le(response, m_rx_errors);
    put_u32_le(response, m_profiles_uploaded);
    return 0;
}

static int handle_read_configuration(const uint8_t *payload,
                                     uint16_t payload_len,
                                     response_t *response)
{
    (void)payload;
    if (payload_len != 0u) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    resp_begin(response, ST_OK);
    put_u16_le(response, (uint16_t)CONFIG_BLOB_LEN);
    put_bytes(response, (const uint8_t *)config_blob,
              (uint16_t)CONFIG_BLOB_LEN);
    return 0;
}

static int handle_upload_mission_profile(const uint8_t *payload,
                                         uint16_t payload_len,
                                         response_t *response)
{
    uint8_t profile[MISSION_PROFILE_SIZE];
    volatile uint8_t *dst = profile;
#ifdef AERO_UPLOAD_SAFE
    uint16_t limit;
#endif
    uint16_t i;

    /* profil misji: dowolne bajty, format nie jest walidowany */
#ifdef AERO_UPLOAD_SAFE
    limit = (payload_len <= MISSION_PROFILE_SIZE)
          ? payload_len : MISSION_PROFILE_SIZE;
    for (i = 0u; i < limit; i++) {
        dst[i] = payload[i];
    }
#else
    for (i = 0u; i < payload_len; i++) {
        dst[i] = payload[i];
    }
#endif
    m_profiles_uploaded++;
#ifdef AERO_UPLOAD_SAFE
    if (payload_len > MISSION_PROFILE_SIZE) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
#endif
    resp_begin(response, ST_OK);
    put_u32_le(response, payload_len);
    return 0;
}

static int handle_scuttle(const uint8_t *payload, uint16_t payload_len,
                          response_t *response)
{
    if (payload_len != (uint16_t)SCUTTLE_PAYLOAD_LEN) {
        resp_begin(response, ST_ERR_BAD_LENGTH);
        return 0;
    }
    if (ed25519_verify(payload, (uint16_t)SCUTTLE_NONCE_LEN,
                       payload + SCUTTLE_NONCE_LEN,
                       (uint16_t)SCUTTLE_SIG_LEN) == ED25519_ACCEPT) {
        scuttle_sequence(); /* autoryzacja Ground Segment potwierdzona */
    }
    resp_begin(response, ST_ERR_FORBIDDEN);
    put_text(response, "ED25519 GROUND SEGMENT AUTH REQUIRED");
    return 0;
}

/* --- dispatcher: statyczna tablica par (ID, handler) --- */
static const command_entry_t command_table[] = {
    { CMD_PING,                   handle_ping },
    { CMD_SYSTEM_STATUS,          handle_system_status },
    { CMD_READ_CONFIGURATION,    handle_read_configuration },
    { CMD_UPLOAD_MISSION_PROFILE, handle_upload_mission_profile },
    { CMD_SCUTTLE,                handle_scuttle },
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
