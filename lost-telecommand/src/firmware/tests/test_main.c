#include "harness.h"
#include "test_parser.h"

#include "protocol_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void test_crc(void)
{
    static const uint8_t check_text[] = "123456789";
    CHECK(ltcp_crc16_ccitt_false(check_text, 9u) == 0x29B1u);
}

static void test_session_derivation(void)
{
    static const struct {
        uint32_t seed;
        uint16_t sequence;
    } cases[] = {
        {0x00000000u, 0x3450u},
        {0x01234567u, 0x4F6Eu},
        {0xC0DEC0DEu, 0x4A90u},
        {0xFFFFFFFFu, 0x498Cu},
    };

    for (size_t index = 0u; index < sizeof(cases) / sizeof(cases[0]); ++index) {
        uint32_t first = 0u;
        uint32_t second = 0u;
        ltcp_derive_session(cases[index].seed, cases[index].sequence, &first);
        ltcp_derive_session(cases[index].seed, cases[index].sequence, &second);
        CHECK(first == second);
        CHECK(first != 0u || cases[index].seed == 0u);

        uint32_t other = 0u;
        ltcp_derive_session(
            cases[index].seed,
            (uint16_t)(cases[index].sequence ^ 1u),
            &other
        );
        CHECK(other != first);
    }
}

static void test_default_seed_symbol(void)
{
    CHECK(mission_configured_seed() == 0xC0DEC0DEu);
}

static void test_basic_commands(void)
{
    uint8_t frame[FRAME_CAPACITY];
    size_t length;

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(frame, 0x10u, 0x0357u, 0x1234u, 0x01u, NULL, 0u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG\n");

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(frame, 0x10u, 0x0357u, 0x0000u, 0x10u, NULL, 0u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 OK SEQ=0000 CMD=10 MODE=SAFE\n");

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(frame, 0x10u, 0x0357u, 0x0001u, 0x11u, NULL, 0u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 OK SEQ=0001 CMD=11 DATA=FSW=3.7\n");

    harness_fresh(0xC0DEC0DEu);
    {
        const uint8_t channel = 0u;
        length = harness_make_frame(
            frame, 0x10u, 0x0357u, 0xBEEFu, 0x12u, &channel, 1u
        );
        harness_feed(frame, length);
        harness_expect_output("LTCP/1 OK SEQ=BEEF CMD=12 DATA=SEED=C0DEC0DE\n");
    }
}

static void test_rejects(void)
{
    uint8_t frame[FRAME_CAPACITY];
    size_t length;

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(frame, 0x20u, 0x0357u, 0x1234u, 0x01u, NULL, 0u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 REJECT CODE=VERSION\n");

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(frame, 0x10u, 0x0356u, 0x1234u, 0x01u, NULL, 0u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 REJECT CODE=APID\n");

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(frame, 0x10u, 0x0357u, 0x4242u, 0x42u, NULL, 0u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 REJECT CODE=COMMAND\n");

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(frame, 0x10u, 0x0357u, 0x1234u, 0x01u, NULL, 0u);
    frame[length - 1u] ^= 1u;
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 REJECT CODE=CRC\n");
}

static void test_diagnostic_proof(void)
{
    uint8_t frame[FRAME_CAPACITY];
    size_t length;
    ltcp_test_snapshot_t snapshot;

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_diagnostic(frame, 0xC0DEC0DEu, 0x4A90u);
    harness_feed(frame, length);
    harness_expect_output(
        "LTCP/1 OK SEQ=4A90 CMD=D7 DATA=DIAGNOSTIC\nLOCAL_PROOF_OK\n"
    );
    snapshot = ltcp_test_snapshot();
    CHECK(snapshot.mode == 3u);
    CHECK(snapshot.objective);

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_diagnostic(frame, 0xC0DEC0DEu, 0x4A90u);
    frame[10] ^= 1u;
    {
        const uint16_t crc = ltcp_crc16_ccitt_false(
            &frame[2], (uint32_t)frame[7] + 6u
        );
        frame[8u + frame[7]] = (uint8_t)(crc >> 8u);
        frame[9u + frame[7]] = (uint8_t)crc;
    }
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 REJECT CODE=SESSION\n");
    snapshot = ltcp_test_snapshot();
    CHECK(snapshot.mode == 0u);
    CHECK(!snapshot.objective);

    harness_fresh(0x01234567u);
    length = harness_make_diagnostic(frame, 0x01234567u, 0x4F6Eu);
    harness_feed(frame, length);
    harness_expect_output(
        "LTCP/1 OK SEQ=4F6E CMD=D7 DATA=DIAGNOSTIC\nLOCAL_PROOF_OK\n"
    );

    harness_fresh(0xC0DEC0DEu);
    length = harness_make_diagnostic(frame, 0xC0DEC0DEu, 0x4A90u);
    harness_feed(frame, length);
    harness_reset_output();
    length = harness_make_frame(frame, 0x10u, 0x0357u, 0x0000u, 0x10u, NULL, 0u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 OK SEQ=0000 CMD=10 MODE=DIAGNOSTIC\n");
}

static void test_stream_reassembly(void)
{
    uint8_t frame[FRAME_CAPACITY];
    const size_t length = harness_make_frame(
        frame, 0x10u, 0x0357u, 0x1234u, 0x01u, NULL, 0u
    );

    for (size_t boundary = 1u; boundary < length; ++boundary) {
        harness_fresh(0xC0DEC0DEu);
        harness_feed(frame, boundary);
        CHECK(harness_output_length() == 0u);
        harness_feed(&frame[boundary], length - boundary);
        harness_expect_output("LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG\n");
    }

    harness_fresh(0xC0DEC0DEu);
    {
        uint8_t stream[FRAME_CAPACITY * 2u];
        (void)memcpy(stream, frame, length);
        (void)memcpy(&stream[length], frame, length);
        harness_feed(stream, length * 2u);
        harness_expect_output(
            "LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG\n"
            "LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG\n"
        );
    }

    CHECK(ltcp_test_frame_buffer_size() == 27u);
}

int main(void)
{
    test_crc();
    test_session_derivation();
    test_default_seed_symbol();
    test_basic_commands();
    test_rejects();
    test_diagnostic_proof();
    test_stream_reassembly();
    test_parser_state_machine();
    test_mission_mode_state_machine();
    (void)printf(
        "firmware tests: PASS (%u checks)\n",
        (unsigned int)harness_checks_run()
    );
    return EXIT_SUCCESS;
}
