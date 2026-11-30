/* AERO-03 — protokol LTCP/1 (Little Telecommand Protocol).
 *
 * Format ramki (wszystkie pola wielobajtowe LITTLE-ENDIAN):
 *   offset 0   (2 bajty)  magic: 0x4C 0x54 ("LT")
 *   offset 2   (1 bajt)   wersja: 0x01
 *   offset 3   (1 bajt)   typ: 0x01=request, 0x02=response
 *   offset 4   (2 bajty)  numer sekwencji (LE)
 *   offset 6   (4 bajty)  Command ID (LE)
 *   offset 10  (2 bajty)  dlugosc payloadu N (LE, N <= 256)
 *   offset 12  (N)        payload (maks. 256 bajtow)
 *   offset 12+N (4 bajty) CRC32 (LE) — od wersji do konca payloadu, bez magic
 */
#ifndef AERO_LTCP_H
#define AERO_LTCP_H

#include <stdint.h>
#include <stddef.h>

#define LTCP_MAGIC0        0x4Cu /* 'L' */
#define LTCP_MAGIC1        0x54u /* 'T' */
#define LTCP_VERSION       0x01u
#define LTCP_MAX_PAYLOAD   256u
#define LTCP_HEADER_SIZE   12u
#define LTCP_CRC_SIZE      4u
#define LTCP_MAX_FRAME_SIZE \
    (LTCP_HEADER_SIZE + LTCP_MAX_PAYLOAD + LTCP_CRC_SIZE)

typedef enum {
    LTCP_REQUEST  = 0x01,
    LTCP_RESPONSE = 0x02,
} ltcp_frame_type_t;

/* Struktura sparsowanej ramki. payload ma stale 256 bajtow — bez alokacji. */
typedef struct {
    uint8_t  frame_type;
    uint16_t sequence;
    uint32_t command_id;
    uint16_t payload_len;
    uint8_t  payload[LTCP_MAX_PAYLOAD];
} ltcp_frame_t;

typedef enum {
    LTCP_PARSE_NEED_MORE = 0,
    LTCP_PARSE_READY     = 1,
    LTCP_PARSE_ERROR     = 2, /* odrzucona ramka; parser juz zsynchronizowany */
} ltcp_parse_result_t;

/* Parser strumieniowy; przechowuje surowe bajty od wersji do CRC wlacznie. */
typedef struct {
    int      state;
    uint16_t idx;          /* liczba odebranych bajtow w buforze raw */
    uint16_t payload_len;  /* dlugosc payloadu z naglowka */
    uint8_t  raw[LTCP_HEADER_SIZE - 2u + LTCP_MAX_PAYLOAD + LTCP_CRC_SIZE];
} ltcp_parser_t;

void ltcp_parser_init(ltcp_parser_t *p);

/* Feed jednego bajtu; przy LTCP_PARSE_READY wypelnia *out. */
ltcp_parse_result_t ltcp_parser_feed(ltcp_parser_t *p, uint8_t byte,
                                      ltcp_frame_t *out);

/* Serializacja ramki do bufora out. Zwraca dlugosc lub 0 przy bledzie
 * (za dlugi payload lub za maly bufor). Nigdy nie pisze poza out_cap. */
size_t ltcp_build_frame(uint8_t frame_type, uint16_t sequence,
                        uint32_t command_id,
                        const uint8_t *payload, uint16_t payload_len,
                        uint8_t *out, size_t out_cap);

#endif /* AERO_LTCP_H */
