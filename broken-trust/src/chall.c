/* AERO-02 — chall.c — glowna petla firmware modulu AERO-RELAY-02.
 *
 * Petla: odbior bajtow z UART (polling), parser strumieniowy LTCP/1,
 * dla kazdej poprawnej ramki request wywolanie dispatchera komend
 * i odeslanie ramki odpowiedzi z tym samym numerem sekwencji
 * oraz tym samym Command ID.
 */
#include "platform.h"
#include "uart.h"
#include "ltcp.h"
#include "commands.h"

static uint8_t out_frame[LTCP_MAX_FRAME_SIZE];

static void send_frame(const ltcp_frame_t *req, const uint8_t *data,
                        uint16_t len)
{
    size_t n;

    n = ltcp_build_frame((uint8_t)LTCP_RESPONSE, req->sequence,
                         req->command_id, data, len,
                         out_frame, sizeof(out_frame));
    if (n != 0u) {
        uart_write(out_frame, n);
        commands_note_tx_frame();
    }
}

static void process_request(const ltcp_frame_t *req)
{
    static response_t resp;

    commands_dispatch(req, &resp);
    send_frame(req, resp.data, resp.len);
}

int main(void)
{
    static ltcp_parser_t parser;
    static ltcp_frame_t req;

    uart_init();
    commands_init();
    ltcp_parser_init(&parser);

    for (;;) {
        uint8_t byte = uart_read_byte_blocking();
        ltcp_parse_result_t result = ltcp_parser_feed(&parser, byte, &req);
        if (result == LTCP_PARSE_READY) {
            if (req.frame_type == (uint8_t)LTCP_REQUEST) {
                commands_note_rx_frame((uint32_t)LTCP_HEADER_SIZE
                                       + (uint32_t)req.payload_len
                                       + (uint32_t)LTCP_CRC_SIZE);
                process_request(&req);
            }
        } else if (result == LTCP_PARSE_ERROR) {
            commands_note_rx_error();
        }
    }
}
