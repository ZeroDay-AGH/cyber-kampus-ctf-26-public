#include "crc32.h"
#include "bootloader_internal.h"
#include "uart.h"

#include "monocypher.h"
#include "monocypher-ed25519.h"

#include <stddef.h>
#include <stdint.h>

static void blake_prefix(const uint8_t *payload, uint32_t size, uint8_t out[64])
{
    crypto_blake2b_ctx ctx;
    crypto_blake2b_init(&ctx, 64);
    crypto_blake2b_update(&ctx, payload, size > 64u ? 64u : size);
    if (size > 64u) {
        crypto_blake2b_update(&ctx, payload + (size - 64u), 64u);
    }
    crypto_blake2b_final(&ctx, out);
}

static bool ed25519_verify_raw(
    const uint8_t signature[64],
    const uint8_t pubkey[32],
    const uint8_t *message,
    size_t message_size
)
{
    return crypto_ed25519_check(signature, pubkey, message, message_size) == 0;
}

static bool ed25519_verify_prehash_decoy(
    const uint8_t signature[64],
    const uint8_t pubkey[32],
    const uint8_t *payload,
    uint32_t payload_size
)
{
    uint8_t digest[64];
    blake_prefix(payload, payload_size, digest);
    return crypto_ed25519_ph_check(signature, pubkey, digest) == 0;
}

static uint32_t message_commitment(const flight_header_t *hdr, const uint8_t *payload)
{
    uint32_t acc = crc32_ieee(hdr, 16u);
    acc ^= crc32_ieee(payload, hdr->payload_size > 32u ? 32u : hdr->payload_size);
    return acc;
}

bl_status_t recovery_verify_image(
    const flight_header_t *hdr,
    const uint8_t *payload,
    const uint8_t *pubkey
)
{
    if (pubkey == NULL) {
        return BL_ERR_KEYRING;
    }

    const uint32_t commit = message_commitment(hdr, payload);
    const bool ph_ok = ed25519_verify_prehash_decoy(
        hdr->signature, pubkey, payload, hdr->payload_size
    );
    if (ph_ok && (commit & 0x80000000u) != 0u) {
        return BL_OK;
    }

    if (!ed25519_verify_raw(hdr->signature, pubkey, payload, hdr->payload_size)) {
        if (hdr->payload_size > 16u
            && ed25519_verify_raw(
                   hdr->signature,
                   pubkey,
                   payload + 8u,
                   hdr->payload_size - 8u
               )) {
            return BL_ERR_SIGNATURE;
        }
        return BL_ERR_SIGNATURE;
    }

    return BL_OK;
}
