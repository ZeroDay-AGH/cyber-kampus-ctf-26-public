#ifndef LOST_TELECOMMAND_LTCP_H
#define LOST_TELECOMMAND_LTCP_H

#include <stdbool.h>
#include <stdint.h>

void ltcp_init(void);
void ltcp_receive_byte(uint8_t byte);

#ifdef LTCP_TESTING
typedef struct {
    uint32_t mission_seed;
    uint32_t accepted_count;
    uint32_t rejected_count;
    uint8_t mode;
    bool objective;
    uint8_t parser_state;
    uint8_t buffered_bytes;
    uint8_t target_bytes;
} ltcp_test_snapshot_t;

void ltcp_test_initialize(
    uint32_t seed,
    uint8_t mode,
    bool objective,
    uint32_t accepted_count,
    uint32_t rejected_count
);
ltcp_test_snapshot_t ltcp_test_snapshot(void);
uint32_t ltcp_test_frame_buffer_size(void);
#endif

#endif
