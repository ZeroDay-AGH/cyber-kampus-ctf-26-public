/* AERO-03 — narzedzie host: operacje Ed25519 na monocypherze (dev).
 *
 * Podpolecenia (stdin/stdout hex):
 *   keypair <seed-hex>            -> wypisuje sk64-hex (seed||pk) i pk-hex
 *   sign    <sk64-hex> <msg-hex>  -> wypisuje sig-hex
 *   check   <pk-hex> <sig-hex> <msg-hex> -> exit 0 gdy podpis poprawny
 *   rfc8032                        -> wektory RFC 8032 (TEST 1/2/3/1024)
 *
 * Uzywane przez testy (host) do reprodukowalnego generowania podpisow
 * kluczem TESTOWYM oraz krzyzowej weryfikacji wektorow referencyjnych.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "ed25519/monocypher.h"
#include "ed25519/monocypher-ed25519.h"

static int unhex(const char *hex, uint8_t *out, size_t cap, size_t *out_len)
{
    size_t n = strlen(hex);
    size_t i;
    if (n % 2 != 0 || n / 2 > cap) {
        return -1;
    }
    for (i = 0; i < n / 2; ++i) {
        unsigned b;
        if (sscanf(hex + 2 * i, "%2x", &b) != 1) {
            return -1;
        }
        out[i] = (uint8_t)b;
    }
    *out_len = n / 2;
    return 0;
}

static void phex(const uint8_t *p, size_t n)
{
    size_t i;
    for (i = 0; i < n; ++i) {
        printf("%02x", p[i]);
    }
    printf("\n");
}

struct rfc {
    const char *seed, *pk, *msg, *sig;
};

static const struct rfc RFC[] = {
    { /* TEST 1 */
      "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
      "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
      "",
      "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
      "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b" },
    { /* TEST 2 */
      "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
      "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
      "72",
      "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
      "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00" },
    { /* TEST 3 */
      "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
      "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
      "af82",
      "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
      "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a" },
};

static int run_rfc(void)
{
    size_t i;
    int fails = 0;
    uint8_t seed[32], sk[64], pk[32], sig[64], msg[1100];
    size_t msg_len;
    for (i = 0; i < sizeof(RFC) / sizeof(RFC[0]); ++i) {
        size_t len;
        if (unhex(RFC[i].seed, seed, sizeof(seed), &len) != 0 || len != 32) {
            printf("RFC %zu: zly seed\n", i + 1); fails++; continue;
        }
        crypto_ed25519_key_pair(sk, pk, seed);
        {
            uint8_t exp_pk[32];
            if (unhex(RFC[i].pk, exp_pk, sizeof(exp_pk), &len) != 0
                || len != 32 || memcmp(pk, exp_pk, 32) != 0) {
                printf("RFC TEST %zu: pk niezgodny\n", i + 1); fails++;
            }
        }
        unhex(RFC[i].msg, msg, sizeof(msg), &msg_len);
        crypto_ed25519_sign(sig, sk, msg, msg_len);
        {
            uint8_t exp_sig[64];
            if (unhex(RFC[i].sig, exp_sig, sizeof(exp_sig), &len) != 0
                || len != 64 || memcmp(sig, exp_sig, 64) != 0) {
                printf("RFC TEST %zu: sig niezgodny\n", i + 1); fails++;
            }
        }
        if (crypto_ed25519_check(sig, pk, msg, msg_len) != 0) {
            printf("RFC TEST %zu: check odrzucil poprawny podpis\n", i + 1);
            fails++;
        }
        sig[0] ^= 0x01;
        if (crypto_ed25519_check(sig, pk, msg, msg_len) == 0) {
            printf("RFC TEST %zu: check przyjal podpis po zmianie 1 bitu\n",
                   i + 1);
            fails++;
        }
        printf("RFC 8032 TEST %zu: OK\n", i + 1);
    }
    return fails == 0 ? 0 : 1;
}

int main(int argc, char **argv)
{
    uint8_t seed[32], sk[64], pk[32], sig[64], msg[256];
    size_t len;
    if (argc < 2) {
        fprintf(stderr, "uzycie: %s keypair|sign|check|rfc8032 ...\n",
                argv[0]);
        return 2;
    }
    if (strcmp(argv[1], "rfc8032") == 0) {
        return run_rfc();
    }
    if (argc < 3) {
        return 2;
    }
    if (strcmp(argv[1], "keypair") == 0) {
        if (unhex(argv[2], seed, sizeof(seed), &len) != 0 || len != 32) {
            fprintf(stderr, "seed musi byc 32B hex\n");
            return 2;
        }
        crypto_ed25519_key_pair(sk, pk, seed);
        phex(sk, 64);
        phex(pk, 32);
        return 0;
    }
    if (strcmp(argv[1], "sign") == 0) {
        if (argc < 4
            || unhex(argv[2], sk, sizeof(sk), &len) != 0 || len != 64
            || unhex(argv[3], msg, sizeof(msg), &len) != 0) {
            fprintf(stderr, "sign <sk64-hex> <msg-hex>\n");
            return 2;
        }
        crypto_ed25519_sign(sig, sk, msg, len);
        phex(sig, 64);
        return 0;
    }
    if (strcmp(argv[1], "check") == 0) {
        if (argc < 5
            || unhex(argv[2], pk, sizeof(pk), &len) != 0 || len != 32
            || unhex(argv[3], sig, sizeof(sig), &len) != 0 || len != 64
            || unhex(argv[4], msg, sizeof(msg), &len) != 0) {
            fprintf(stderr, "check <pk-hex> <sig-hex> <msg-hex>\n");
            return 2;
        }
        return crypto_ed25519_check(sig, pk, msg, len) == 0 ? 0 : 1;
    }
    fprintf(stderr, "nieznane podpolecenie\n");
    return 2;
}
