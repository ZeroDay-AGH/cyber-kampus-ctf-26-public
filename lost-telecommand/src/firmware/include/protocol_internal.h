#ifndef LOST_TELECOMMAND_PROTOCOL_INTERNAL_H
#define LOST_TELECOMMAND_PROTOCOL_INTERNAL_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    LTCP_ERROR_LENGTH,
    LTCP_ERROR_VERSION,
    LTCP_ERROR_CRC,
    LTCP_ERROR_APID,
    LTCP_ERROR_COMMAND,
    LTCP_ERROR_PAYLOAD,
    LTCP_ERROR_STATE,
    LTCP_ERROR_SESSION
} ltcp_error_t;

typedef struct {
    uint32_t mission_seed;
    uint32_t accepted_count;
    uint32_t rejected_count;
    uint8_t mode;
    bool objective;
} mission_snapshot_t;

uint16_t ltcp_crc16_ccitt_false(const uint8_t *bytes, uint32_t length);
void ltcp_derive_session(uint32_t seed, uint16_t sequence, uint32_t *response);

uint32_t mission_configured_seed(void);
void mission_state_init(void);
void mission_reject(ltcp_error_t error);
void mission_handle_frame(const uint8_t *frame, uint8_t body_length);

#ifdef LTCP_TESTING
void mission_test_initialize(
    uint32_t seed,
    uint8_t mode,
    bool objective,
    uint32_t accepted_count,
    uint32_t rejected_count
);
mission_snapshot_t mission_test_snapshot(void);
#endif

#endif
