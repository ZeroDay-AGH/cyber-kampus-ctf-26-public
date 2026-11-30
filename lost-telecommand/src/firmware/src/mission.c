#include "protocol_internal.h"

#include "uart.h"

#include <stdbool.h>
#include <stdint.h>

#define COMMAND_PING 0x01u
#define COMMAND_GET_STATUS 0x10u
#define COMMAND_GET_VERSION 0x11u
#define COMMAND_GET_TELEMETRY 0x12u
#define COMMAND_SET_MODE 0x20u
#define COMMAND_ENTER_DIAGNOSTIC 0xD7u

#define DIAGNOSTIC_ID 0x07u
#define DEFAULT_MISSION_SEED 0xC0DEC0DEu

#define MODE_SAFE 0x00u
#define MODE_STANDBY 0x01u
#define MODE_RUNNING 0x02u
#define MODE_DIAGNOSTIC 0x03u

/*
 * Little-endian u32 at fixed flash address 0x00000400 (see linker.ld).
 * Local builds keep the default; the verifier overwrites this word per session.
 */
uint32_t ltcp_mission_seed __attribute__((section(".mission_seed"), used)) =
    DEFAULT_MISSION_SEED;

typedef struct {
    uint32_t mission_seed;
    uint32_t accepted_count;
    uint32_t rejected_count;
    uint8_t mode;
    bool objective;
} mission_state_t;

static mission_state_t mission_state;

uint32_t mission_configured_seed(void)
{
    return ltcp_mission_seed;
}

static void emit_hex_digit(uint8_t value)
{
    static const char digits[] = "0123456789ABCDEF";
    uart_putc(digits[value & 0x0Fu]);
}

static void emit_hex8(uint8_t value)
{
    emit_hex_digit((uint8_t)(value >> 4u));
    emit_hex_digit(value);
}

static void emit_hex16(uint16_t value)
{
    emit_hex8((uint8_t)(value >> 8u));
    emit_hex8((uint8_t)value);
}

static void emit_hex32(uint32_t value)
{
    emit_hex16((uint16_t)(value >> 16u));
    emit_hex16((uint16_t)value);
}

static const char *mode_name(uint8_t mode)
{
    if (mode == MODE_SAFE) {
        return "SAFE";
    }
    if (mode == MODE_STANDBY) {
        return "STANDBY";
    }
    if (mode == MODE_RUNNING) {
        return "RUNNING";
    }
    return "DIAGNOSTIC";
}

static const char *error_name(ltcp_error_t error)
{
    switch (error) {
    case LTCP_ERROR_LENGTH:
        return "LENGTH";
    case LTCP_ERROR_VERSION:
        return "VERSION";
    case LTCP_ERROR_CRC:
        return "CRC";
    case LTCP_ERROR_APID:
        return "APID";
    case LTCP_ERROR_COMMAND:
        return "COMMAND";
    case LTCP_ERROR_PAYLOAD:
        return "PAYLOAD";
    case LTCP_ERROR_STATE:
        return "STATE";
    case LTCP_ERROR_SESSION:
        return "SESSION";
    default:
        return "COMMAND";
    }
}

static void emit_ok_prefix(uint16_t sequence, uint8_t command)
{
    uart_write("LTCP/1 OK SEQ=");
    emit_hex16(sequence);
    uart_write(" CMD=");
    emit_hex8(command);
}

static void emit_success_prefix(uint16_t sequence, uint8_t command)
{
    emit_ok_prefix(sequence, command);
    uart_write(" DATA=");
}

static uint16_t load_le16(const uint8_t *bytes)
{
    return (uint16_t)((uint16_t)bytes[0] | ((uint16_t)bytes[1] << 8u));
}

static uint32_t load_le32(const uint8_t *bytes)
{
    return (uint32_t)bytes[0]
        | ((uint32_t)bytes[1] << 8u)
        | ((uint32_t)bytes[2] << 16u)
        | ((uint32_t)bytes[3] << 24u);
}

static void accept_text(uint16_t sequence, uint8_t command, const char *text)
{
    mission_state.accepted_count += 1u;
    emit_success_prefix(sequence, command);
    uart_write(text);
    uart_putc('\n');
}

static void handle_telemetry(uint16_t sequence, uint8_t channel)
{
    mission_state.accepted_count += 1u;
    emit_success_prefix(sequence, COMMAND_GET_TELEMETRY);
    if (channel == 0u) {
        uart_write("SEED=");
        emit_hex32(mission_state.mission_seed);
    } else if (channel == 1u) {
        uart_write("ACCEPTED=");
        emit_hex32(mission_state.accepted_count);
    } else {
        uart_write("REJECTED=");
        emit_hex32(mission_state.rejected_count);
    }
    uart_putc('\n');
}

void mission_state_init(void)
{
    mission_state.mission_seed = mission_configured_seed();
    mission_state.mode = MODE_SAFE;
    mission_state.accepted_count = 0u;
    mission_state.rejected_count = 0u;
    mission_state.objective = false;
}

void mission_reject(ltcp_error_t error)
{
    mission_state.rejected_count += 1u;
    uart_write("LTCP/1 REJECT CODE=");
    uart_write(error_name(error));
    uart_putc('\n');
}

void mission_handle_frame(const uint8_t *frame, uint8_t body_length)
{
    const uint8_t command = frame[8];
    const uint8_t payload_length = (uint8_t)(body_length - 1u);
    const uint8_t *payload = &frame[9];
    const uint16_t sequence = load_le16(&frame[5]);

    switch (command) {
    case COMMAND_PING:
        if (payload_length != 0u) {
            mission_reject(LTCP_ERROR_PAYLOAD);
            return;
        }
        accept_text(sequence, command, "PONG");
        return;

    case COMMAND_GET_STATUS:
        if (payload_length != 0u) {
            mission_reject(LTCP_ERROR_PAYLOAD);
            return;
        }
        mission_state.accepted_count += 1u;
        /* Status reports MODE=… directly; it is not a DATA= payload field. */
        emit_ok_prefix(sequence, command);
        uart_write(" MODE=");
        uart_write(mode_name(mission_state.mode));
        uart_putc('\n');
        return;

    case COMMAND_GET_VERSION:
        if (payload_length != 0u) {
            mission_reject(LTCP_ERROR_PAYLOAD);
            return;
        }
        accept_text(sequence, command, "FSW=3.7");
        return;

    case COMMAND_GET_TELEMETRY:
        if ((payload_length != 1u) || (payload[0] > 2u)) {
            mission_reject(LTCP_ERROR_PAYLOAD);
            return;
        }
        handle_telemetry(sequence, payload[0]);
        return;

    case COMMAND_SET_MODE:
        if ((payload_length != 1u) || (payload[0] > MODE_RUNNING)) {
            mission_reject(LTCP_ERROR_PAYLOAD);
            return;
        }
        if (mission_state.mode == MODE_DIAGNOSTIC) {
            mission_reject(LTCP_ERROR_STATE);
            return;
        }
        mission_state.mode = payload[0];
        mission_state.accepted_count += 1u;
        emit_success_prefix(sequence, command);
        uart_write("MODE=");
        uart_write(mode_name(mission_state.mode));
        uart_putc('\n');
        return;

    case COMMAND_ENTER_DIAGNOSTIC: {
        // uint16_t expected_sequence;
        uint32_t expected_response;

        if ((payload_length != 5u) || (payload[0] != DIAGNOSTIC_ID)) {
            mission_reject(LTCP_ERROR_PAYLOAD);
            return;
        }

        // if ((mission_state.mode != MODE_SAFE) || mission_state.objective) {
        //     mission_reject(LTCP_ERROR_STATE);
        //     return;
        // }

        if (mission_state.mode != MODE_SAFE && mission_state.mode != MODE_DIAGNOSTIC) {
            mission_reject(LTCP_ERROR_STATE);
            return;
        }

        ltcp_derive_session(
            mission_state.mission_seed,
            sequence,
            &expected_response
        );
        // if (sequence != expected_sequence) {
        //     mission_reject(LTCP_ERROR_SESSION);
        //     return;
        // }
        if (load_le32(&payload[1]) != expected_response) {
            mission_reject(LTCP_ERROR_SESSION);
            return;
        }

        mission_state.mode = MODE_DIAGNOSTIC;
        mission_state.objective = true;
        mission_state.accepted_count += 1u;
        
        emit_success_prefix(sequence, command);
        uart_write("DIAGNOSTIC\n");
        uart_write("LOCAL_PROOF_OK\n");
        
        return;
    }

    default:
        mission_reject(LTCP_ERROR_COMMAND);
        return;
    }
}

#ifdef LTCP_TESTING
void mission_test_initialize(
    uint32_t seed,
    uint8_t mode,
    bool objective,
    uint32_t accepted_count,
    uint32_t rejected_count
)
{
    mission_state.mission_seed = seed;
    mission_state.mode = mode;
    mission_state.objective = objective;
    mission_state.accepted_count = accepted_count;
    mission_state.rejected_count = rejected_count;
}

mission_snapshot_t mission_test_snapshot(void)
{
    mission_snapshot_t snapshot;
    snapshot.mission_seed = mission_state.mission_seed;
    snapshot.accepted_count = mission_state.accepted_count;
    snapshot.rejected_count = mission_state.rejected_count;
    snapshot.mode = mission_state.mode;
    snapshot.objective = mission_state.objective;
    return snapshot;
}
#endif
