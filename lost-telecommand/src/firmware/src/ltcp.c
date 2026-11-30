#include "ltcp.h"

#include "protocol_internal.h"

#include <stdint.h>

#define LTCP_SYNC_FIRST 0xD3u
#define LTCP_SYNC_SECOND 0x91u
#define LTCP_CONTROL 0x10u
#define LTCP_APID 0x0357u
#define LTCP_MIN_BODY_LENGTH 1u
#define LTCP_MAX_BODY_LENGTH 17u
#define LTCP_MAX_FRAME_LENGTH 27u

typedef enum {
    PARSER_SEEK_FIRST_SYNC = 0,
    PARSER_SEEK_SECOND_SYNC = 1,
    PARSER_COLLECT_HEADER = 2,
    PARSER_COLLECT_REMAINDER = 3
} parser_state_t;

static uint8_t frame_buffer[LTCP_MAX_FRAME_LENGTH];
static uint8_t buffered_bytes;
static uint8_t target_bytes;
static parser_state_t parser_state;

static void parser_reset(void)
{
    buffered_bytes = 0u;
    target_bytes = 0u;
    parser_state = PARSER_SEEK_FIRST_SYNC;
}

static void validate_candidate(void)
{
    const uint8_t body_length = frame_buffer[7];
    const uint16_t received_crc = (uint16_t)(
        ((uint16_t)frame_buffer[8u + body_length] << 8u)
        | (uint16_t)frame_buffer[9u + body_length]
    );

    if (frame_buffer[2] != LTCP_CONTROL) {
        mission_reject(LTCP_ERROR_VERSION);
        return;
    }

    if (ltcp_crc16_ccitt_false(&frame_buffer[2], (uint32_t)(6u + body_length))
            != received_crc) {
        mission_reject(LTCP_ERROR_CRC);
        return;
    }

    const uint16_t apid = (uint16_t)(
        ((uint16_t)frame_buffer[3] << 8u) | (uint16_t)frame_buffer[4]
    );
    if (apid != LTCP_APID) {
        mission_reject(LTCP_ERROR_APID);
        return;
    }

    mission_handle_frame(frame_buffer, body_length);
}

void ltcp_init(void)
{
    mission_state_init();
    parser_reset();
}

void ltcp_receive_byte(uint8_t byte)
{
    switch (parser_state) {
    case PARSER_SEEK_FIRST_SYNC:
        if (byte == LTCP_SYNC_FIRST) {
            frame_buffer[0] = byte;
            buffered_bytes = 1u;
            parser_state = PARSER_SEEK_SECOND_SYNC;
        }
        break;

    case PARSER_SEEK_SECOND_SYNC:
        if (byte == LTCP_SYNC_SECOND) {
            frame_buffer[1] = byte;
            buffered_bytes = 2u;
            parser_state = PARSER_COLLECT_HEADER;
        } else if (byte == LTCP_SYNC_FIRST) {
            frame_buffer[0] = byte;
            buffered_bytes = 1u;
        } else {
            parser_reset();
        }
        break;

    case PARSER_COLLECT_HEADER:
        frame_buffer[buffered_bytes] = byte;
        ++buffered_bytes;
        if (buffered_bytes == 8u) {
            const uint8_t body_length = frame_buffer[7];
            if ((body_length < LTCP_MIN_BODY_LENGTH)
                    || (body_length > LTCP_MAX_BODY_LENGTH)) {
                mission_reject(LTCP_ERROR_LENGTH);
                parser_reset();
            } else {
                target_bytes = (uint8_t)(10u + body_length);
                parser_state = PARSER_COLLECT_REMAINDER;
            }
        }
        break;

    case PARSER_COLLECT_REMAINDER:
        frame_buffer[buffered_bytes] = byte;
        ++buffered_bytes;
        if (buffered_bytes == target_bytes) {
            validate_candidate();
            parser_reset();
        }
        break;

    default:
        parser_reset();
        break;
    }
}

#ifdef LTCP_TESTING
void ltcp_test_initialize(
    uint32_t seed,
    uint8_t mode,
    bool objective,
    uint32_t accepted_count,
    uint32_t rejected_count
)
{
    mission_test_initialize(seed, mode, objective, accepted_count, rejected_count);
    parser_reset();
}

ltcp_test_snapshot_t ltcp_test_snapshot(void)
{
    const mission_snapshot_t mission = mission_test_snapshot();
    ltcp_test_snapshot_t snapshot;

    snapshot.mission_seed = mission.mission_seed;
    snapshot.accepted_count = mission.accepted_count;
    snapshot.rejected_count = mission.rejected_count;
    snapshot.mode = mission.mode;
    snapshot.objective = mission.objective;
    snapshot.parser_state = (uint8_t)parser_state;
    snapshot.buffered_bytes = buffered_bytes;
    snapshot.target_bytes = target_bytes;
    return snapshot;
}

uint32_t ltcp_test_frame_buffer_size(void)
{
    return (uint32_t)sizeof(frame_buffer);
}
#endif
