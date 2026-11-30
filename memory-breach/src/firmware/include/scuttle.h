/* AERO-03 — procedura autodestrukcji SCUTTLE i weryfikator podpisu. */
#ifndef AERO_SCUTTLE_H
#define AERO_SCUTTLE_H

#include <stdint.h>

/* Format payloadu SCUTTLE: nonce 16 B + podpis Ed25519 64 B. */
#define SCUTTLE_NONCE_LEN    16u
#define SCUTTLE_SIG_LEN      64u
#define SCUTTLE_PAYLOAD_LEN  (SCUTTLE_NONCE_LEN + SCUTTLE_SIG_LEN) /* 80 */

#define ED25519_REJECT 0
#define ED25519_ACCEPT 1

/*
 * Weryfikacja podpisu Ground Segment (Ed25519) nad nonce.
 * Zwraca ED25519_ACCEPT tylko dla poprawnego podpisu.
 */
int ed25519_verify(const uint8_t *nonce, uint16_t nonce_len,
                   const uint8_t *sig, uint16_t sig_len);

/*
 * Wewnetrzna sekwencja autodestrukcji urzadzenia.
 * UWAGA (dev): funkcja celowo NIE jest osiagalna z protokolu LTCP/1 —
 * jedyna referencja znajduje sie na sciezce sukcesu weryfikacji podpisu
 * w handlerze SCUTTLE.
 */
void scuttle_sequence(void);

#endif /* AERO_SCUTTLE_H */
