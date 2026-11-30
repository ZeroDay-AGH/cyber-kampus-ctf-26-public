#include "harness.h"
#include "test_parser.h"

#include <string.h>

/* Mirrors parser_state_t in ltcp.c */
enum {
    STATE_SEEK_FIRST = 0,
    STATE_SEEK_SECOND = 1,
    STATE_COLLECT_HEADER = 2,
    STATE_COLLECT_REMAINDER = 3
};

static void expect_parser(
    uint8_t state,
    uint8_t buffered,
    uint8_t target
)
{
    const ltcp_test_snapshot_t snap = ltcp_test_snapshot();
    CHECK(snap.parser_state == state);
    CHECK(snap.buffered_bytes == buffered);
    CHECK(snap.target_bytes == target);
}

static void feed_byte(uint8_t byte)
{
    ltcp_receive_byte(byte);
}

void test_parser_state_machine(void)
{
    uint8_t frame[FRAME_CAPACITY];
    const size_t ping_len = harness_make_frame(
        frame, 0x10u, 0x0357u, 0x1234u, 0x01u, NULL, 0u
    );

    /* Idle after reset */
    harness_fresh(0xC0DEC0DEu);
    expect_parser(STATE_SEEK_FIRST, 0u, 0u);

    /* Noise before sync is ignored */
    feed_byte(0x00u);
    feed_byte(0xFFu);
    feed_byte(0x91u);
    expect_parser(STATE_SEEK_FIRST, 0u, 0u);
    CHECK(harness_output_length() == 0u);

    /* First sync advances to SEEK_SECOND */
    feed_byte(0xD3u);
    expect_parser(STATE_SEEK_SECOND, 1u, 0u);

    /* Wrong second byte (not D3) resets */
    feed_byte(0x00u);
    expect_parser(STATE_SEEK_FIRST, 0u, 0u);

    /* Repeated D3 stays in SEEK_SECOND with one buffered sync */
    feed_byte(0xD3u);
    expect_parser(STATE_SEEK_SECOND, 1u, 0u);
    feed_byte(0xD3u);
    expect_parser(STATE_SEEK_SECOND, 1u, 0u);

    /* Complete sync → COLLECT_HEADER */
    feed_byte(0x91u);
    expect_parser(STATE_COLLECT_HEADER, 2u, 0u);

    /* Header bytes accumulate until length byte at offset 7 */
    feed_byte(frame[2]);
    expect_parser(STATE_COLLECT_HEADER, 3u, 0u);
    feed_byte(frame[3]);
    feed_byte(frame[4]);
    feed_byte(frame[5]);
    feed_byte(frame[6]);
    expect_parser(STATE_COLLECT_HEADER, 7u, 0u);

    /* Valid body_length=1 → COLLECT_REMAINDER with target=11 */
    feed_byte(frame[7]);
    expect_parser(STATE_COLLECT_REMAINDER, 8u, 11u);

    /* Partial remainder keeps state */
    feed_byte(frame[8]);
    expect_parser(STATE_COLLECT_REMAINDER, 9u, 11u);
    feed_byte(frame[9]);
    expect_parser(STATE_COLLECT_REMAINDER, 10u, 11u);
    CHECK(harness_output_length() == 0u);

    /* Final CRC byte completes frame and resets */
    feed_byte(frame[10]);
    harness_expect_output("LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG\n");
    expect_parser(STATE_SEEK_FIRST, 0u, 0u);

    /* Invalid body length rejects and resets without collecting remainder */
    harness_fresh(0xC0DEC0DEu);
    feed_byte(0xD3u);
    feed_byte(0x91u);
    feed_byte(0x10u);
    feed_byte(0x03u);
    feed_byte(0x57u);
    feed_byte(0x00u);
    feed_byte(0x00u);
    feed_byte(0x00u); /* body_length below minimum */
    harness_expect_output("LTCP/1 REJECT CODE=LENGTH\n");
    expect_parser(STATE_SEEK_FIRST, 0u, 0u);

    harness_fresh(0xC0DEC0DEu);
    feed_byte(0xD3u);
    feed_byte(0x91u);
    feed_byte(0x10u);
    feed_byte(0x03u);
    feed_byte(0x57u);
    feed_byte(0x00u);
    feed_byte(0x00u);
    feed_byte(0x12u); /* body_length above maximum */
    harness_expect_output("LTCP/1 REJECT CODE=LENGTH\n");
    expect_parser(STATE_SEEK_FIRST, 0u, 0u);

    /* Truncated frame: abort via ltcp_init clears buffer mid-collect */
    harness_fresh(0xC0DEC0DEu);
    harness_feed(frame, ping_len - 1u);
    expect_parser(STATE_COLLECT_REMAINDER, (uint8_t)(ping_len - 1u), 11u);
    ltcp_init();
    expect_parser(STATE_SEEK_FIRST, 0u, 0u);
    CHECK(ltcp_test_snapshot().mode == 0u);

    /* Sync byte embedded after failed length: recover and accept next frame */
    harness_fresh(0xC0DEC0DEu);
    {
        uint8_t stream[8u + FRAME_CAPACITY];
        stream[0] = 0xD3u;
        stream[1] = 0x91u;
        stream[2] = 0x10u;
        stream[3] = 0x03u;
        stream[4] = 0x57u;
        stream[5] = 0x00u;
        stream[6] = 0x00u;
        stream[7] = 0xD3u; /* invalid length that looks like a new sync */
        (void)memcpy(&stream[8], frame, ping_len);
        harness_feed(stream, 8u + ping_len);
        harness_expect_output(
            "LTCP/1 REJECT CODE=LENGTH\n"
            "LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG\n"
        );
        expect_parser(STATE_SEEK_FIRST, 0u, 0u);
    }

    /* After CRC reject, parser returns to SEEK_FIRST and can accept again */
    harness_fresh(0xC0DEC0DEu);
    {
        uint8_t bad[FRAME_CAPACITY];
        size_t length = harness_make_frame(
            bad, 0x10u, 0x0357u, 0x1234u, 0x01u, NULL, 0u
        );
        bad[length - 1u] ^= 1u;
        harness_feed(bad, length);
        harness_expect_output("LTCP/1 REJECT CODE=CRC\n");
        expect_parser(STATE_SEEK_FIRST, 0u, 0u);
        harness_feed(frame, ping_len);
        harness_expect_output("LTCP/1 OK SEQ=1234 CMD=01 DATA=PONG\n");
        expect_parser(STATE_SEEK_FIRST, 0u, 0u);
    }

    /* Longer frame sets matching target_bytes (body_length=6 → target=16) */
    harness_fresh(0xC0DEC0DEu);
    {
        uint8_t diagnostic[FRAME_CAPACITY];
        const size_t length = harness_make_diagnostic(
            diagnostic, 0xC0DEC0DEu, 0x4A90u
        );
        harness_feed(diagnostic, 8u);
        expect_parser(STATE_COLLECT_REMAINDER, 8u, 16u);
        harness_feed(&diagnostic[8], length - 8u);
        harness_expect_output(
            "LTCP/1 OK SEQ=4A90 CMD=D7 DATA=DIAGNOSTIC\nLOCAL_PROOF_OK\n"
        );
        expect_parser(STATE_SEEK_FIRST, 0u, 0u);
    }
}

void test_mission_mode_state_machine(void)
{
    uint8_t frame[FRAME_CAPACITY];
    size_t length;
    ltcp_test_snapshot_t snap;
    const uint8_t standby = 1u;
    const uint8_t safe = 0u;

    /* SAFE → STANDBY → SAFE */
    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(
        frame, 0x10u, 0x0357u, 0x0001u, 0x20u, &standby, 1u
    );
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 OK SEQ=0001 CMD=20 DATA=MODE=STANDBY\n");
    snap = ltcp_test_snapshot();
    CHECK(snap.mode == 1u);
    CHECK(!snap.objective);

    length = harness_make_frame(
        frame, 0x10u, 0x0357u, 0x0002u, 0x20u, &safe, 1u
    );
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 OK SEQ=0002 CMD=20 DATA=MODE=SAFE\n");
    snap = ltcp_test_snapshot();
    CHECK(snap.mode == 0u);

    /* STANDBY rejects diagnostic */
    harness_fresh(0xC0DEC0DEu);
    length = harness_make_frame(
        frame, 0x10u, 0x0357u, 0x0001u, 0x20u, &standby, 1u
    );
    harness_feed(frame, length);
    harness_reset_output();
    length = harness_make_diagnostic(frame, 0xC0DEC0DEu, 0x4A90u);
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 REJECT CODE=STATE\n");
    snap = ltcp_test_snapshot();
    CHECK(snap.mode == 1u);
    CHECK(!snap.objective);

    /* SAFE → DIAGNOSTIC; GET_STATUS reflects mode; SET_MODE rejected */
    harness_fresh(0xC0DEC0DEu);
    length = harness_make_diagnostic(frame, 0xC0DEC0DEu, 0x4A90u);
    harness_feed(frame, length);
    harness_reset_output();
    snap = ltcp_test_snapshot();
    CHECK(snap.mode == 3u);
    CHECK(snap.objective);

    length = harness_make_frame(
        frame, 0x10u, 0x0357u, 0x0010u, 0x10u, NULL, 0u
    );
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 OK SEQ=0010 CMD=10 MODE=DIAGNOSTIC\n");

    length = harness_make_frame(
        frame, 0x10u, 0x0357u, 0x0011u, 0x20u, &safe, 1u
    );
    harness_feed(frame, length);
    harness_expect_output("LTCP/1 REJECT CODE=STATE\n");
    snap = ltcp_test_snapshot();
    CHECK(snap.mode == 3u);
    CHECK(snap.objective);

    /* SET_MODE RUNNING enters RUNNING locally (remote proxy may intercept). */
    {
        const uint8_t running = 2u;
        harness_fresh(0xC0DEC0DEu);
        length = harness_make_frame(
            frame, 0x10u, 0x0357u, 0x00AAu, 0x20u, &running, 1u
        );
        harness_feed(frame, length);
        harness_expect_output(
            "LTCP/1 OK SEQ=00AA CMD=20 DATA=MODE=RUNNING\n"
        );
        snap = ltcp_test_snapshot();
        CHECK(snap.mode == 2u);
        CHECK(!snap.objective);

        length = harness_make_diagnostic(frame, 0xC0DEC0DEu, 0x4A90u);
        harness_feed(frame, length);
        harness_expect_output("LTCP/1 REJECT CODE=STATE\n");
        snap = ltcp_test_snapshot();
        CHECK(snap.mode == 2u);
    }
}
