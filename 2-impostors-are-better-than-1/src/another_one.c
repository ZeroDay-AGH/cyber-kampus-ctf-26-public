#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stddef.h>

#define MAX_INPUT 256
#define MAX_OUTPUT 4096
#define N 32

const int route[N] = {4,23,12,10,26,11,17,16,29,24,31,20,22,15,28,14,19,13,1,21,8,9,6,18,27,5,7,3,25,30,0,2};
const char *cipher_base = "1v6aubqAAF7SrXVVimWVNyqi7i+R6Z6zIRNzg68+B90=";
const char expected[N] = "c7c672d5a53a4119025ab7ec87ab1066";

/* ================ MD5  =============== */

static const uint32_t K[64] = {
    0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee,
    0xf57c0faf, 0x4787c62a, 0xa8304613, 0xfd469501,
    0x698098d8, 0x8b44f7af, 0xffff5bb1, 0x895cd7be,
    0x6b901122, 0xfd987193, 0xa679438e, 0x49b40821,
    0xf61e2562, 0xc040b340, 0x265e5a51, 0xe9b6c7aa,
    0xd62f105d, 0x02441453, 0xd8a1e681, 0xe7d3fbc8,
    0x21e1cde6, 0xc33707d6, 0xf4d50d87, 0x455a14ed,
    0xa9e3e905, 0xfcefa3f8, 0x676f02d9, 0x8d2a4c8a,
    0xfffa3942, 0x8771f681, 0x6d9d6122, 0xfde5380c,
    0xa4beea44, 0x4bdecfa9, 0xf6bb4b60, 0xbebfbc70,
    0x289b7ec6, 0xeaa127fa, 0xd4ef3085, 0x04881d05,
    0xd9d4d039, 0xe6db99e5, 0x1fa27cf8, 0xc4ac5665,
    0xf4292244, 0x432aff97, 0xab9423a7, 0xfc93a039,
    0x655b59c3, 0x8f0ccc92, 0xffeff47d, 0x85845dd1,
    0x6fa87e4f, 0xfe2ce6e0, 0xa3014314, 0x4e0811a1,
    0xf7537e82, 0xbd3af235, 0x2ad7d2bb, 0xeb86d391
};

static const unsigned S[64] = {
    7,12,17,22, 7,12,17,22, 7,12,17,22, 7,12,17,22,
    5, 9,14,20, 5, 9,14,20, 5, 9,14,20, 5, 9,14,20,
    4,11,16,23, 4,11,16,23, 4,11,16,23, 4,11,16,23,
    6,10,15,21, 6,10,15,21, 6,10,15,21, 6,10,15,21
};

static uint8_t rotl8(uint8_t x, unsigned n)
{
    n &= 7;
    return (uint8_t)((x << n) | (x >> ((8 - n) & 7)));
}

static uint32_t rotate_left(uint32_t x, unsigned n)
{
    return (x << n) | (x >> (32 - n));
}

static uint32_t read_le32(const uint8_t *p)
{
    return (uint32_t)p[0]
        | ((uint32_t)p[1] << 8)
        | ((uint32_t)p[2] << 16)
        | ((uint32_t)p[3] << 24);
}

static void write_le32(uint8_t *p, uint32_t x)
{
    p[0] = (uint8_t)x;
    p[1] = (uint8_t)(x >> 8);
    p[2] = (uint8_t)(x >> 16);
    p[3] = (uint8_t)(x >> 24);
}

static void md5_process_block(uint32_t state[4], const uint8_t block[64])
{
    uint32_t M[16];
    for (unsigned i = 0; i < 16; ++i)
        M[i] = read_le32(block + 4 * i);

    uint32_t a = state[0], b = state[1];
    uint32_t c = state[2], d = state[3];

    for (unsigned i = 0; i < 64; ++i) {
        uint32_t f;
        unsigned g;

        if (i < 16) {
            f = (b & c) | (~b & d);
            g = i;
        } else if (i < 32) {
            f = (d & b) | (~d & c);
            g = (5 * i + 1) % 16;
        } else if (i < 48) {
            f = b ^ c ^ d;
            g = (3 * i + 5) % 16;
        } else {
            f = c ^ (b | ~d);
            g = (7 * i) % 16;
        }

        uint32_t temp = d;
        d = c;
        c = b;
        b += rotate_left(a + f + K[i] + M[g], S[i]);
        a = temp;
    }

    state[0] += a;
    state[1] += b;
    state[2] += c;
    state[3] += d;
}

void md5(const uint8_t *data, size_t len, uint8_t digest[16])
{
    uint32_t state[4] = {
        0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476
    };

    size_t full_blocks = len / 64;
    for (size_t i = 0; i < full_blocks; ++i)
        md5_process_block(state, data + 64 * i);

    size_t remaining = len % 64;
    uint8_t tail[128] = {0};

    if (remaining != 0)
        memcpy(tail, data + 64 * full_blocks, remaining);

    tail[remaining] = 0x80;

    size_t padded_len = (remaining < 56) ? 64 : 128;
    uint64_t bit_len = (uint64_t)len * 8;

    for (unsigned i = 0; i < 8; ++i)
        tail[padded_len - 8 + i] = (uint8_t)(bit_len >> (8 * i));

    md5_process_block(state, tail);
    if (padded_len == 128)
        md5_process_block(state, tail + 64);

    for (unsigned i = 0; i < 4; ++i)
        write_le32(digest + 4 * i, state[i]);
}

/* ================= BASE64 ================= */

int b64_value(char c) {
    if (c >= 'A' && c <= 'Z') return c - 'A';
    if (c >= 'a' && c <= 'z') return c - 'a' + 26;
    if (c >= '0' && c <= '9') return c - '0' + 52;
    if (c == '+') return 62;
    if (c == '/') return 63;
    return -1;
}

unsigned char *base64_decode(const char *input, int *out_len) {
    int len = strlen(input);
    int padding = 0;

    if (input[len - 1] == '=') padding++;
    if (input[len - 2] == '=') padding++;

    *out_len = (len * 3) / 4 - padding;

    unsigned char *output = malloc(*out_len);
    if (!output) return NULL;

    int j = 0;

    for (int i = 0; i < len; i += 4) {
        int a = b64_value(input[i]);
        int b = b64_value(input[i + 1]);
        int c = input[i + 2] == '=' ? 0 : b64_value(input[i + 2]);
        int d = input[i + 3] == '=' ? 0 : b64_value(input[i + 3]);

        int triple = (a << 18) | (b << 12) | (c << 6) | d;

        if (j < *out_len) output[j++] = (triple >> 16) & 0xFF;
        if (j < *out_len) output[j++] = (triple >> 8) & 0xFF;
        if (j < *out_len) output[j++] = triple & 0xFF;
    }

    return output;
}

/* ================= HEX  ================= */

char *to_hex(const unsigned char *str)
{
    if (str == NULL)
        return NULL;

    size_t len = 16;
    char *hex = malloc(len * 2 + 1);   /* 2 chars per byte + '\0' */
    if (hex == NULL)
        return NULL;

    static const char digits[] = "0123456789abcdef";

    for (size_t i = 0; i < len; i++) {
        hex[2 * i]     = digits[str[i] >> 4];    /* high nibble */
        hex[2 * i + 1] = digits[str[i] & 0x0F];  /* low nibble  */
    }
    hex[len * 2] = '\0';

    return hex;
}

/* ================= MAIN ================= */

int main() {
    unsigned char user_password[MAX_INPUT];
    unsigned char xor_key[MAX_INPUT];
    uint8_t reordered[N];
    const char *SECRET = "GwgdATg7FAoSshwnazSCzp/FBGKLSzP4"; // zakodowany string postaci (among_us ^ zero_day)MD5('among_us')
    uint8_t plain[N];


    // pobranie hasla
    printf("Password: ");
    scanf("%255s", user_password);
    int user_len = strlen(user_password);

    // zdekodowanie czesci SECRETU
    int secret_len;
    char unsigned *secret = base64_decode(SECRET, &secret_len);
    char first_8_secret[9];
    memcpy(first_8_secret, secret, 8);

    /* Tworzenie klucza: user_password XOR SECRET = among_us*/
    for (int i = 0; i < user_len; i++) {
        xor_key[i] = user_password[i] ^ first_8_secret[i % 8];
    }

    // utworzenie skrótu z hasla
    char unsigned *real_key = malloc(16);
    md5(xor_key, user_len, real_key);
    char *real_key_hex = to_hex(real_key);

    // przemaglowanie haslem
    int cipher_len;
    char unsigned *cipher = base64_decode(cipher_base, &cipher_len);
    for (int i = 0; i < N; ++i)
        reordered[i] = cipher[route[i]];

    uint8_t state = real_key_hex[0] ^ 0x6d;

    for (int i = 0; i < N; ++i){
        uint8_t k = real_key_hex[(i * 5 + 3) & 31];
        uint8_t mask = rotl8((k + state + i), i & 7);
        plain[i] = reordered[i] ^ mask;
        state = (uint8_t)(rotl8(state, i)+ plain[i] + real_key_hex[i & 31]);
    }

    // utworzenie skrótu z odszyfrowanej wartosci
    char unsigned *plain_hash = malloc(16);
    md5(plain, N, plain_hash);
    char *plain_hash_hex = to_hex(plain_hash);
    
    if(memcmp(plain_hash_hex, expected, N) != 0) {
        printf("Nice try!\n");
        return 1;
    }

    fwrite(plain, 1, N, stdout);
    putchar('\n');

    return 0;
}
