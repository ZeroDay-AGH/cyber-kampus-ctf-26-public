/* AERO-03 — LTCP/1: parser strumieniowy + serializer.
 *
 * Wymagania parsera (bezwzgledne):
 *   - odrzuca payload dlugosci > 256 (i wraca do skanowania magic),
 *   - nigdy nie pisze poza buforami,
 *   - po bledzie synchronizuje sie od kolejnego bajtu (resync),
 *   - ramka ze zlym CRC: ciche odrzucenie,
 *   - nie ujawnia niezainicjalizowanej pamieci.
 */
#include "ltcp.h"
#include "crc32.h"

enum {
    ST_MAGIC_L = 0,
    ST_MAGIC_T,
    ST_HDR,     /* wersja, typ, seq, cmd, len — 10 bajtow */
    ST_PAYLOAD,
    ST_CRC,
};

#define LTCP_HDR_LEN 10u /* wersja..len, bez magic */

static uint16_t rd_u16(const uint8_t *p)
{
    return (uint16_t)((uint16_t)p[0] | ((uint16_t)p[1] << 8));
}

static uint32_t rd_u32(const uint8_t *p)
{
    return (uint32_t)p[0]
         | ((uint32_t)p[1] << 8)
         | ((uint32_t)p[2] << 16)
         | ((uint32_t)p[3] << 24);
}

static void wr_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
}

static void wr_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

/* Resync: dany bajt moze byc poczatkiem nowej ramki. */
static void parser_resync(ltcp_parser_t *p, uint8_t byte)
{
    p->idx = 0u;
    if (byte == LTCP_MAGIC0) {
        p->state = ST_MAGIC_T;
    } else {
        p->state = ST_MAGIC_L;
    }
}

void ltcp_parser_init(ltcp_parser_t *p)
{
    p->state = ST_MAGIC_L;
    p->idx = 0u;
    p->payload_len = 0u;
}

ltcp_parse_result_t ltcp_parser_feed(ltcp_parser_t *p, uint8_t byte,
                                     ltcp_frame_t *out)
{
    switch (p->state) {
    case ST_MAGIC_L:
        if (byte == LTCP_MAGIC0) {
            p->state = ST_MAGIC_T;
        }
        return LTCP_PARSE_NEED_MORE;

    case ST_MAGIC_T:
        if (byte == LTCP_MAGIC1) {
            p->state = ST_HDR;
            p->idx = 0u;
        } else if (byte == LTCP_MAGIC0) {
            /* 'L' moze rozpoczac nowa ramke — zostajemy w MAGIC_T */
        } else {
            p->state = ST_MAGIC_L;
        }
        return LTCP_PARSE_NEED_MORE;

    case ST_HDR:
        p->raw[p->idx] = byte;
        p->idx++;
        if (p->idx == 1u) {
            if (p->raw[0] != LTCP_VERSION) {
                parser_resync(p, byte);
                return LTCP_PARSE_ERROR;
            }
            return LTCP_PARSE_NEED_MORE;
        }
        if (p->idx < LTCP_HDR_LEN) {
            return LTCP_PARSE_NEED_MORE;
        }
        /* caly naglowek — sprawdzamy dlugosc payloadu */
        p->payload_len = rd_u16(&p->raw[8]);
        if (p->payload_len > LTCP_MAX_PAYLOAD) {
            parser_resync(p, byte);
            return LTCP_PARSE_ERROR;
        }
        p->state = (p->payload_len == 0u) ? ST_CRC : ST_PAYLOAD;
        return LTCP_PARSE_NEED_MORE;

    case ST_PAYLOAD:
        p->raw[p->idx] = byte;
        p->idx++;
        if (p->idx == (uint16_t)(LTCP_HDR_LEN + p->payload_len)) {
            p->state = ST_CRC;
        }
        return LTCP_PARSE_NEED_MORE;

    case ST_CRC:
        p->raw[p->idx] = byte;
        p->idx++;
        if (p->idx <
            (uint16_t)(LTCP_HDR_LEN + p->payload_len + LTCP_CRC_SIZE)) {
            return LTCP_PARSE_NEED_MORE;
        }
        {
            uint32_t computed = crc32_buf(p->raw,
                                          (size_t)(LTCP_HDR_LEN + p->payload_len));
            uint32_t received = rd_u32(&p->raw[LTCP_HDR_LEN + p->payload_len]);
            uint16_t i;
            /* powrot do skanowania niezaleznie od wyniku */
            p->state = ST_MAGIC_L;
            p->idx = 0u;
            if (computed != received) {
                return LTCP_PARSE_ERROR; /* ciche odrzucenie */
            }
            out->frame_type = p->raw[1];
            out->sequence = rd_u16(&p->raw[2]);
            out->command_id = rd_u32(&p->raw[4]);
            out->payload_len = p->payload_len;
            for (i = 0u; i < p->payload_len; ++i) {
                out->payload[i] = p->raw[LTCP_HDR_LEN + i];
            }
            return LTCP_PARSE_READY;
        }

    default:
        p->state = ST_MAGIC_L;
        return LTCP_PARSE_ERROR;
    }
}

size_t ltcp_build_frame(uint8_t frame_type, uint16_t sequence,
                        uint32_t command_id,
                        const uint8_t *payload, uint16_t payload_len,
                        uint8_t *out, size_t out_cap)
{
    size_t total;
    uint16_t i;

    if (payload_len > LTCP_MAX_PAYLOAD) {
        return 0u;
    }
    total = LTCP_HEADER_SIZE + (size_t)payload_len + LTCP_CRC_SIZE;
    if (out_cap < total) {
        return 0u;
    }
    out[0] = (uint8_t)LTCP_MAGIC0;
    out[1] = (uint8_t)LTCP_MAGIC1;
    out[2] = (uint8_t)LTCP_VERSION;
    out[3] = frame_type;
    wr_u16(&out[4], sequence);
    wr_u32(&out[6], command_id);
    wr_u16(&out[10], payload_len);
    for (i = 0u; i < payload_len; ++i) {
        out[LTCP_HEADER_SIZE + i] = payload[i];
    }
    /* CRC: od wersji (offset 2) do konca payloadu:
     * wersja(1) + typ(1) + seq(2) + cmd(4) + len(2) + payload(N) */
    wr_u32(&out[LTCP_HEADER_SIZE + payload_len],
           crc32_buf(&out[2], (size_t)payload_len + 10u));
    return total;
}
