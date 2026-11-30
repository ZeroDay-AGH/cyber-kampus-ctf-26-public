/* AERO-02 — implementacja maszyny stanow sesji (session.c).
 *
 * Stan urzadzenia: jedna sesja biezaca + jeden slot snapshotu zawieszonej
 * sesji (RAM — reset urzadzenia kasuje oba). Identyfikatory sesji sa
 * nadawane sekwencyjnie od 1 po uruchomieniu.
 */
#include <stdint.h>
#include "session.h"

static session_t g_session;
static session_t g_snap;
static uint32_t  g_next_id = 1u;

static void sess_clear(session_t *s)
{
    s->state = SESS_NONE;
    s->id = 0u;
    s->role_requested = ROLE_NONE;
    s->role_granted = ROLE_NONE;
    s->auth_status = AUTH_NONE;
}

void session_reset(void)
{
    sess_clear(&g_session);
    sess_clear(&g_snap);
    g_next_id = 1u;
}

const session_t *session_current(void)
{
    return &g_session;
}

const session_t *session_snapshot(void)
{
    return &g_snap;
}

const session_t *session_visible(void)
{
    if (g_session.state == SESS_ACTIVE) {
        return &g_session;
    }
    if (g_snap.state == SESS_SUSPENDED) {
        return &g_snap;
    }
    return &g_session;
}

uint8_t session_open(void)
{
    if (g_session.state != SESS_NONE || g_snap.state != SESS_NONE) {
        return SESSRES_BAD_STATE;
    }
    sess_clear(&g_session);
    g_session.state = SESS_ACTIVE;
    g_session.id = g_next_id;
    g_next_id++;
    g_session.role_requested = ROLE_NONE;
    g_session.role_granted = ROLE_OPERATOR;
    g_session.auth_status = AUTH_NONE;
    return SESSRES_OK;
}

uint8_t session_close(void)
{
    if (g_session.state != SESS_ACTIVE) {
        return SESSRES_BAD_STATE;
    }
    sess_clear(&g_session);
    return SESSRES_OK;
}

uint8_t session_auth_begin(uint8_t role)
{
    if (role != ROLE_SERVICE) {
        return SESSRES_BAD_LENGTH;
    }
    if (g_session.state != SESS_ACTIVE
            || g_session.auth_status != AUTH_NONE) {
        return SESSRES_BAD_STATE;
    }
    g_session.role_requested = role;
    g_session.auth_status = AUTH_IN_PROGRESS;
    return SESSRES_OK;
}

uint8_t session_auth_confirm(void)
{
    /* Potwierdzenie autoryzacji SERVICE wymaga podpisu Ground Segment
     * (counter-signature) wystawionego przez HSM naziemnego segmentu.
     * Przechwyty modul nie utrzymuje kluczy publicznych segmentu i nie
     * moze zweryfikowac zadnego tokenu — odmowa jest jedynym wynikiem. */
    if (g_session.state != SESS_ACTIVE
            || g_session.auth_status != AUTH_IN_PROGRESS) {
        return SESSRES_BAD_STATE;
    }
    return SESSRES_BAD_STATE;
}

uint8_t session_suspend(void)
{
    if (g_session.state != SESS_ACTIVE || g_snap.state != SESS_NONE) {
        return SESSRES_BAD_STATE;
    }
    g_snap = g_session;
    g_snap.state = SESS_SUSPENDED;
    sess_clear(&g_session);
    return SESSRES_OK;
}

uint8_t session_resume(uint32_t id)
{
    if (g_snap.state != SESS_SUSPENDED || id != g_snap.id) {
        return SESSRES_BAD_STATE;
    }
    g_session = g_snap;
    g_session.state = SESS_ACTIVE;
    /* Przywracamy efektywna role wznowionej sesji z jej deskryptora. */
    g_session.role_granted = g_snap.role_requested;
    sess_clear(&g_snap);
    return SESSRES_OK;
}

uint8_t session_export_allowed(void)
{
    if (g_session.state != SESS_ACTIVE) {
        return SESSRES_BAD_STATE;
    }
    if (g_session.role_granted != ROLE_SERVICE) {
        return SESSRES_FORBIDDEN;
    }
    return SESSRES_OK;
}
