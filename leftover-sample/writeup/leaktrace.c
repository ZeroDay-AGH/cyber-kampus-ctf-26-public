/*
 * Minimal heap-leak monitor: tracks malloc/calloc/realloc/free and, at exit,
 * hexdumps every block that was never freed.
 *
 *   gcc -m32 -shared -fPIC -O2 -o leaktrace.so leaktrace.c
 *   echo 'zeroday{' | LD_PRELOAD=./leaktrace.so ./chall
 *
 * Only blocks allocated from the main executable are reported (libc's own
 * stdio buffers are filtered out by caller address).
 */
#define _GNU_SOURCE
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

extern void *__libc_malloc(size_t);
extern void *__libc_calloc(size_t, size_t);
extern void *__libc_realloc(void *, size_t);
extern void __libc_free(void *);

#define MAXB 4096
static struct { void *p; size_t n; void *caller; } tab[MAXB];
static int busy;

static int from_main(void *caller)
{
    /* non-PIE i386 executable lives at 0x08048000.. */
    return (unsigned long)caller < 0x10000000UL;
}

static void track(void *p, size_t n, void *caller)
{
    int i;
    if (!p || busy || !from_main(caller))
        return;
    for (i = 0; i < MAXB; i++)
        if (!tab[i].p) {
            tab[i].p = p; tab[i].n = n; tab[i].caller = caller;
            return;
        }
}

static void untrack(void *p)
{
    int i;
    if (!p)
        return;
    for (i = 0; i < MAXB; i++)
        if (tab[i].p == p) {
            tab[i].p = 0;
            return;
        }
}

void *malloc(size_t n)
{
    void *p = __libc_malloc(n);
    track(p, n, __builtin_return_address(0));
    return p;
}

void *calloc(size_t a, size_t b)
{
    void *p = __libc_calloc(a, b);
    track(p, a * b, __builtin_return_address(0));
    return p;
}

void *realloc(void *o, size_t n)
{
    void *p = __libc_realloc(o, n);
    untrack(o);
    track(p, n, __builtin_return_address(0));
    return p;
}

void free(void *p)
{
    untrack(p);
    __libc_free(p);
}

static void report(void)
{
    char line[256];
    int i, j, k, len;
    busy = 1;
    for (i = 0; i < MAXB; i++) {
        unsigned char *b = tab[i].p;
        if (!b)
            continue;
        len = snprintf(line, sizeof line, "[leak] %zu bytes @ %p (alloc from %p)\n",
                       tab[i].n, (void *)b, tab[i].caller);
        write(2, line, len);
        for (j = 0; j < (int)tab[i].n; j += 16) {
            len = snprintf(line, sizeof line, "  %04x:", j);
            for (k = j; k < j + 16 && k < (int)tab[i].n; k++)
                len += snprintf(line + len, sizeof line - len, " %02x", b[k]);
            len += snprintf(line + len, sizeof line - len, "  |");
            for (k = j; k < j + 16 && k < (int)tab[i].n; k++)
                line[len++] = (b[k] >= 0x20 && b[k] < 0x7f) ? b[k] : '.';
            line[len++] = '|';
            line[len++] = '\n';
            write(2, line, len);
        }
    }
}

/*
 * A movfuscated binary's _start never calls __libc_start_main, so ld.so's
 * _dl_fini is never registered and __attribute__((destructor)) never runs.
 * exit() still runs atexit() handlers, so register the report that way.
 */
__attribute__((constructor)) static void init(void)
{
    atexit(report);
}
