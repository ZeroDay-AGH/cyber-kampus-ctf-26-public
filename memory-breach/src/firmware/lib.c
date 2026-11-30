/* AERO-03 — minimalne funkcje pamieciowe dla buildu freestanding.
 *
 * GCC w trybie freestanding moze wygenerowac wywolania memcpy/memset
 * (np. przy kopiowaniu struktur), wiec musimy je dostarczyc.
 * Implementacje sa proste i deterministyczne.
 */
#include <stddef.h>

void *memcpy(void *dst, const void *src, size_t n)
{
    unsigned char *d = (unsigned char *)dst;
    const unsigned char *s = (const unsigned char *)src;
    while (n != 0u) {
        *d = *s;
        ++d;
        ++s;
        --n;
    }
    return dst;
}

void *memset(void *dst, int c, size_t n)
{
    unsigned char *d = (unsigned char *)dst;
    while (n != 0u) {
        *d = (unsigned char)c;
        ++d;
        --n;
    }
    return dst;
}
