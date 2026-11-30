/* AERO-03 — scuttle.c — procedura autodestrukcji + weryfikator podpisu.
 *
 * Weryfikacja podpisu Ground Segment: Ed25519 (RFC 8032) implementacja
 * Monocypher 4.0.3 (src/firmware/ed25519/, licencja BSD-2/CC-0).
 * Weryfikowanym komunikatem sa DOKLADNIE 16 bajtow nonce z zadania
 * SCUTTLE. Klucz publiczny Ground Segment jest osadzony w firmware
 * (gs_release_key.h) — jest jawny. Klucz prywatny nigdy nie opuscil
 * Ground Segment; w przechwyconym egzemplarzu nie istnieje zadna
 * droga jego uzyskania ani podmiany zaufanego klucza (brak komendy
 * zapisu klucza; pamiec kodu tylko do odczytu).
 *
 * AERO_TEST_KEY (dev): build testowy uzywa publicznego klucza
 * TESTOWEGO z dev/crypto/gs_test_key.h — wylacznie do stalych testow
 * pozytywnych; nigdy w wydaniu ani na serwerze.
 */
#include "platform.h"
#include "uart.h"
#include "uart1.h"
#include "scuttle.h"
#include "ed25519/monocypher.h"
#include "ed25519/monocypher-ed25519.h"

#ifdef AERO_TEST_KEY
#include "gs_test_key.h"          /* dev/crypto/ (wariant testowy) */
#define GS_PUBLIC_KEY gs_test_key
#else
#include "ed25519/gs_release_key.h" /* klucz WYDANIA Ground Segment */
#define GS_PUBLIC_KEY gs_release_key
#endif

int ed25519_verify(const uint8_t *nonce, uint16_t nonce_len,
                   const uint8_t *sig, uint16_t sig_len)
{
    if (nonce == 0 || sig == 0
        || nonce_len != (uint16_t)SCUTTLE_NONCE_LEN
        || sig_len != (uint16_t)SCUTTLE_SIG_LEN) {
        return ED25519_REJECT;
    }
    if (crypto_ed25519_check(sig, GS_PUBLIC_KEY, nonce,
                             (size_t)SCUTTLE_NONCE_LEN) != 0) {
        return ED25519_REJECT;
    }
    return ED25519_ACCEPT;
}

/*
 * Wewnetrzna sekwencja autodestrukcji. Bezargumentowa i samowystarczalna:
 * dziala z dowolnym stanem stosu, korzysta wylacznie z wlasnych putsow
 * (bez dzielenia, bez 64-bit, bez danych ze stosu wywolujacego). Po
 * uruchomieniu nie wraca — deterministyczny stop urzadzenia.
 */
void scuttle_sequence(void)
{
    uart0_puts("AUTODESTRUCT SEQUENCE ARMED\r\n");
    uart0_puts("SATELLITE TERMINATION IN T-03\r\n");
    uart0_puts("T-02\r\n");
    uart0_puts("T-01\r\n");
    uart0_puts("CORE TERMINATED\r\n");
    uart1_puts("AERO3:SCUTTLE:ARMED\r\n");
    for (;;) {
        /* autodestrukcja jest procesem jednorazowym — stop */
    }
}
