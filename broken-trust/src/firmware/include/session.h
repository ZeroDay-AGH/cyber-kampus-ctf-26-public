/* AERO-02 — maszyna stanow sesji i autoryzacji modulu AERO-RELAY-02.
 *
 * Model sesji (kolejnosc pol = kolejnosc w odpowiedzi SESSION_STATUS):
 *   state | id | role_requested | role_granted | auth_status
 *
 * Roznica miedzy rola ZADANA a PRZYZNANA:
 *   role_requested — rola, o ktora poproszono w AUTH_BEGIN,
 *   role_granted   — rola faktycznie obowiazujaca w sesji.
 */
#ifndef AERO_SESSION_H
#define AERO_SESSION_H

#include <stdint.h>

/* Role. */
#define ROLE_NONE     0x00u
#define ROLE_OPERATOR 0x01u
#define ROLE_SERVICE  0x02u

/* Status autoryzacji. Status COMPLETED nie istnieje: przechwyty modul
 * AERO-RELAY-02 nie ma dostepu do HSM Ground Segment, wiec autoryzacje
 * SERVICE mozna rozpoczac, ale nigdy ukonczyc. */
#define AUTH_NONE        0x00u
#define AUTH_IN_PROGRESS 0x01u

/* Stan sesji. */
#define SESS_NONE      0x00u
#define SESS_ACTIVE    0x01u
#define SESS_SUSPENDED 0x02u

/* Kody wyniku operacji sesji — zgodne 1:1 ze statusami LTCP (commands.h). */
#define SESSRES_OK         0x00u
#define SESSRES_BAD_LENGTH 0x02u
#define SESSRES_BAD_STATE  0x03u
#define SESSRES_FORBIDDEN  0x05u

typedef struct {
    uint8_t  state;
    uint32_t id;
    uint8_t  role_requested;
    uint8_t  role_granted;
    uint8_t  auth_status;
} session_t;

/* Pelny reset (uruchomienie / restart urzadzenia). */
void session_reset(void);

/* Sesja biezaca i snapshot zawieszonej sesji (do wyswietlenia). */
const session_t *session_current(void);
const session_t *session_snapshot(void);

/* Sesja "widoczna" dla SESSION_STATUS: aktywna, a jesli jej nie ma —
 * zawieszona (snapshot). Gdy brak obu — wskaznik do sesji biezacej
 * (w stanie SESS_NONE). */
const session_t *session_visible(void);

/* Operacje — zwracaja kod wyniku (SESSRES_*). */
uint8_t session_open(void);
uint8_t session_close(void);
uint8_t session_auth_begin(uint8_t role);
uint8_t session_auth_confirm(void);
uint8_t session_suspend(void);
uint8_t session_resume(uint32_t id);

/* Uprawnienie do eksportu archiwum: kontrola WYLACZNIE po role_granted
 * aktywnej sesji (SESSRES_OK / SESSRES_FORBIDDEN / SESSRES_BAD_STATE). */
uint8_t session_export_allowed(void);

#endif /* AERO_SESSION_H */
