/* AERO-03 — chall.c — glowna petla firmware OBC satelity AERO-CORE-03.
 *
 * Petla: odbior bajtow z UART0 (polling), parser strumieniowy LTCP/1,
 * dla kazdej poprawnej ramki request wywolanie dispatchera komend
 * i odeslanie ramki odpowiedzi z tym samym numerem sekwencji
 * oraz tym samym Command ID.
 *
 * UART1 (kanal supervisorowy) nie jest tu uzywany — patrz scuttle.c.
 */
#include "platform.h"
#include "uart.h"
#include "uart1.h"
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
        uart0_write(out_frame, n);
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

    uart0_init();
    uart1_init();
    commands_init();
    ltcp_parser_init(&parser);

    uart0_puts("\r\nAERO-CORE-03 OBC\r\nFW 1.3.7 LTCP/1 READY\r\n");

    for (;;) {
        uint8_t byte = uart0_read_byte_blocking();
        ltcp_parse_result_t result = ltcp_parser_feed(&parser, byte, &req);
        if (result == LTCP_PARSE_READY) {
            if (req.frame_type == (uint8_t)LTCP_REQUEST) {
                commands_note_rx_frame();
                process_request(&req);
            }
        } else if (result == LTCP_PARSE_ERROR) {
            commands_note_rx_error();
        }
    }
}
