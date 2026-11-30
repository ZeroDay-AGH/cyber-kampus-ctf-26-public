/*
 * Leftover Sample - MedBay sample integrity checker.
 *
 * Built with the M/o/Vfuscator (movcc), so the shipped binary is (almost) only
 * mov instructions. Keep this file C89: lcc does not accept // comments,
 * mixed declarations or <stdint.h>.
 *
 * Check = chained-keystream compare (algorithm check) AND SHA-256 (final gate).
 *
 * Intended bug: every compared byte gets a heap trace record (pos + supplied
 * byte only - no expected byte, no verdict). The record of the FIRST mismatch is
 * handed to REPORT_FAILURE at the very end, which fills in the report
 * (delta = wanted ^ supplied) and "takes ownership", but was never finished, so
 * that one record is never freed. It is the only place the wanted byte - the
 * next correct flag character - ever reaches the heap, and only after every
 * other record has been wiped and freed: you have to look at what is LEFT at
 * exit. The malloc/free counts and all loop trip counts do not depend on the
 * input, so instruction counting gives no oracle; the leak is the side channel.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "params.h"

#define MAXIN 64

typedef unsigned int u32;

struct trace_rec {
    char tag[8];      /* "TRACE01", "REPORT1" once reported */
    u32 pos;          /* position in the sample */
    u32 got;          /* byte that was supplied */
    u32 delta;        /* report only: wanted ^ supplied */
    u32 flags;        /* report only: 1 */
};

/* ------------------------------------------------------------------ chain */

/*
 * Everything that touches the chain state or the expected bytes is a macro, not
 * a function: in --no-mov-flow builds the call graph is readable, and a value
 * passed as an argument can be read at a breakpoint on the callee (playtest 2
 * read nz(want ^ got) that way). Secrets must never cross a function boundary.
 * KEYBYTE/CHAIN_STEP use the caller's scratch variable `kt`.
 */
#define KEYBYTE(out, s, i) {                         \
    kt = (s) ^ ((s) >> 15);                          \
    kt = kt * 0x2C1B3C6DU;                           \
    kt = kt ^ (kt >> 12) ^ ((i) * 0x9E3779B1U);      \
    out = (kt >> 7) & 0xFFU;                         \
}

#define CHAIN_STEP(s, c, i) {                        \
    s = (s) ^ ((c) * 0x01000193U) ^ (i);             \
    s = (s) + (((s) << 7) | ((s) >> 25));            \
    s = (s) * 0x85EBCA6BU + 0xC2B2AE35U;             \
}

/* ---------------------------------------------------------------- sha256 */

static u32 K256[64] = {
    0x428a2f98U, 0x71374491U, 0xb5c0fbcfU, 0xe9b5dba5U, 0x3956c25bU, 0x59f111f1U, 0x923f82a4U, 0xab1c5ed5U,
    0xd807aa98U, 0x12835b01U, 0x243185beU, 0x550c7dc3U, 0x72be5d74U, 0x80deb1feU, 0x9bdc06a7U, 0xc19bf174U,
    0xe49b69c1U, 0xefbe4786U, 0x0fc19dc6U, 0x240ca1ccU, 0x2de92c6fU, 0x4a7484aaU, 0x5cb0a9dcU, 0x76f988daU,
    0x983e5152U, 0xa831c66dU, 0xb00327c8U, 0xbf597fc7U, 0xc6e00bf3U, 0xd5a79147U, 0x06ca6351U, 0x14292967U,
    0x27b70a85U, 0x2e1b2138U, 0x4d2c6dfcU, 0x53380d13U, 0x650a7354U, 0x766a0abbU, 0x81c2c92eU, 0x92722c85U,
    0xa2bfe8a1U, 0xa81a664bU, 0xc24b8b70U, 0xc76c51a3U, 0xd192e819U, 0xd6990624U, 0xf40e3585U, 0x106aa070U,
    0x19a4c116U, 0x1e376c08U, 0x2748774cU, 0x34b0bcb5U, 0x391c0cb3U, 0x4ed8aa4aU, 0x5b9cca4fU, 0x682e6ff3U,
    0x748f82eeU, 0x78a5636fU, 0x84c87814U, 0x8cc70208U, 0x90befffaU, 0xa4506cebU, 0xbef9a3f7U, 0xc67178f2U
};

#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void sha256_block(u32 *h, unsigned char *p)
{
    u32 w[64];
    u32 a, b, c, d, e, f, g, hh, t1, t2, s0, s1;
    int i;

    for (i = 0; i < 16; i++)
        w[i] = ((u32)p[4 * i] << 24) | ((u32)p[4 * i + 1] << 16) |
               ((u32)p[4 * i + 2] << 8) | (u32)p[4 * i + 3];
    for (i = 16; i < 64; i++) {
        s0 = ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ (w[i - 15] >> 3);
        s1 = ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    a = h[0]; b = h[1]; c = h[2]; d = h[3];
    e = h[4]; f = h[5]; g = h[6]; hh = h[7];
    for (i = 0; i < 64; i++) {
        s1 = ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25);
        t1 = hh + s1 + ((e & f) ^ (~e & g)) + K256[i] + w[i];
        s0 = ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22);
        t2 = s0 + ((a & b) ^ (a & c) ^ (b & c));
        hh = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d;
    h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}

/*
 * Branch-free helpers. lcc turns every C comparison (==, !=, <, &&, ?:) into a
 * cmp/jcc in --no-mov-flow builds, which would make the executed path depend on
 * the input. Everything input-dependent goes through these instead. They are
 * macros (see KEYBYTE) so no compared value is ever a function argument.
 * Arguments must be side-effect free.
 */
#define NZ(x)        ((((x) | (0U - (x))) >> 31))                  /* x != 0 -> 1 */
#define LT31(a, b)   ((((a) - (b)) >> 31))                         /* a < b, < 2^31 */
#define SEL(c, a, b) (((a) & (0U - (c))) | ((b) & ~(0U - (c))))     /* c ? a : b */

/* Always hashes two blocks so the cost does not depend on the input length. */
static void sha256_sample(unsigned char *msg, u32 len, unsigned char *out)
{
    static unsigned char blk[128];
    u32 h[8], h2[8];
    u32 bits, two, tail;
    int i;

    h[0] = 0x6a09e667U; h[1] = 0xbb67ae85U; h[2] = 0x3c6ef372U; h[3] = 0xa54ff53aU;
    h[4] = 0x510e527fU; h[5] = 0x9b05688cU; h[6] = 0x1f83d9abU; h[7] = 0x5be0cd19U;

    for (i = 0; i < 128; i++)
        blk[i] = 0;
    for (i = 0; i < MAXIN; i++)
        blk[i] = (unsigned char)(msg[i] & (0U - LT31((u32)i, len)));
    blk[len] = 0x80;
    two = 1U ^ LT31(len, 56);            /* message needs a second block */
    tail = 64 + 64 * two;
    bits = len * 8;
    blk[tail - 4] = (unsigned char)(bits >> 24);
    blk[tail - 3] = (unsigned char)(bits >> 16);
    blk[tail - 2] = (unsigned char)(bits >> 8);
    blk[tail - 1] = (unsigned char)bits;

    sha256_block(h, blk);
    for (i = 0; i < 8; i++)
        h2[i] = h[i];
    sha256_block(h2, blk + 64);
    for (i = 0; i < 8; i++)
        h[i] = SEL(two, h2[i], h[i]);

    for (i = 0; i < 8; i++) {
        out[4 * i] = (unsigned char)(h[i] >> 24);
        out[4 * i + 1] = (unsigned char)(h[i] >> 16);
        out[4 * i + 2] = (unsigned char)(h[i] >> 8);
        out[4 * i + 3] = (unsigned char)h[i];
    }
}

/* ------------------------------------------------------------- reporting */

static u32 reports_sent;
static u32 scrub_sink;
static struct trace_rec report_scratch;

/* byte-wise copy: keeps the tag out of ltrace (no strcpy per record) */
static void set_tag(struct trace_rec *r, char *t)
{
    int i;
    for (i = 0; i < 8; i++)
        r->tag[i] = t[i];
}

/*
 * REPORT_FAILURE: fills in the failure report and takes ownership of the
 * record; it is supposed to ship it to the MedBay diagnostics log and free it.
 * TODO: never finished. With r == NULL (nothing failed) it writes to a scratch
 * record. Inline (macro) so the wanted byte is never a call argument.
 */
#define REPORT_FAILURE(r, want) {                                              \
    rt = (struct trace_rec *)SEL(NZ((u32)(r)), (u32)(r), (u32)&report_scratch); \
    rt->tag[0] = 'R'; rt->tag[1] = 'E'; rt->tag[2] = 'P'; rt->tag[3] = 'O';     \
    rt->tag[4] = 'R'; rt->tag[5] = 'T'; rt->tag[6] = '1'; rt->tag[7] = 0;       \
    rt->delta = (want) ^ rt->got;                                              \
    rt->flags = 1;                                                             \
    reports_sent = reports_sent + NZ((u32)(r));                                \
    rt = 0;                                                                    \
}

/* overwrite the dead stack area the report pointer was passed through */
static void scrub_stack(void)
{
    u32 junk[64];
    int i;
    for (i = 0; i < 64; i++)
        junk[i] = 0;
    scrub_sink = scrub_sink + junk[7];
}

static void wipe_rec(struct trace_rec *r)
{
    unsigned char *p;
    int i;
    p = (unsigned char *)r;
    for (i = 0; i < (int)sizeof(struct trace_rec); i++)
        p[i] = 0;
}

/* ------------------------------------------------------------------ main */

int main(void)
{
    static unsigned char buf[MAXIN + 8];
    static struct trace_rec *recs[FLAG_LEN + 1];
    static struct trace_rec scratch;
    unsigned char dig[32];
    struct trace_rec *r, *victim, *spare, *failed, *rt;
    u32 s, want, got, len, mism, bad, first, fwant, diff, alive, c, hit, newfirst, kt;
    int i;

    for (i = 0; i < MAXIN + 8; i++)
        buf[i] = 0;

    printf("== MedBay sample integrity checker ==\n");
    printf("sample> ");
    fflush(stdout);
    fgets((char *)buf, MAXIN, stdin);

    /* cut at the first \n / \r / NUL, branch-free */
    len = 0;
    alive = 1;
    for (i = 0; i < MAXIN; i++) {
        c = buf[i];
        alive = alive & NZ(c) & NZ(c ^ '\n') & NZ(c ^ '\r');
        buf[i] = (unsigned char)(c & (0U - alive));
        len = len + alive;
    }

    /* spare record: the reporter is meant to hand one back for the next sample */
    spare = (struct trace_rec *)malloc(sizeof(struct trace_rec));
    wipe_rec(spare);

    /* algorithm check: input-chained keystream */
    s = SEED;
    bad = 0;
    diff = 0;
    first = FLAG_LEN;
    fwant = 0;
    for (i = 0; i < FLAG_LEN; i++) {
        r = (struct trace_rec *)malloc(sizeof(struct trace_rec));
        recs[i] = r;
        KEYBYTE(want, s, (u32)i);
        want = CT[i] ^ want;
        got = buf[i];
        mism = NZ(want ^ got);

        set_tag(r, "TRACE01");
        r->pos = (u32)i;
        r->got = got;
        r->delta = 0;
        r->flags = 0;

        newfirst = mism & (1U ^ bad);
        first = SEL(newfirst, (u32)i, first);
        fwant = SEL(newfirst, want, fwant);
        bad = bad | mism;
        diff = diff | (want ^ got);
        CHAIN_STEP(s, got, (u32)i);
    }
    recs[FLAG_LEN] = 0;
    r = 0;

    failed = recs[first];          /* handed to the reporter below (NULL if none) */

    /*
     * cleanup: wipe + free everything we still own. The handed-off slot frees
     * the spare record instead, so the sequence of libc calls (and the executed
     * code path) is identical for every wrong input - only the leak differs.
     */
    for (i = 0; i < FLAG_LEN; i++) {
        hit = 1U ^ NZ((u32)i ^ first);
        victim = (struct trace_rec *)SEL(hit, (u32)spare, (u32)recs[i]);
        spare = (struct trace_rec *)SEL(hit, 0U, (u32)spare);
        wipe_rec(victim);
        free(victim);
        recs[i] = 0;
    }
    victim = 0;
    wipe_rec((struct trace_rec *)SEL(NZ((u32)spare), (u32)spare, (u32)&scratch));
    free(spare);                   /* NULL when a failure record was handed off */

    /* final gate */
    sha256_sample(buf, len, dig);
    for (i = 0; i < 32; i++)
        diff = diff | (dig[i] ^ SHA_DIGEST[i]);
    diff = diff | (len ^ FLAG_LEN);

    REPORT_FAILURE(failed, fwant); /* ownership moves to the reporter */
    failed = 0;
    fwant = 0;
    want = 0;
    scrub_stack();

    if (diff == 0)
        printf("sample verified. welcome back, crewmate.\n");
    else
        printf("sample rejected.\n");
    fflush(stdout);
    exit((int)NZ(diff));           /* movfuscator's crt would exit(1) either way */
    return 0;
}
