#ifndef KESTREL_KSTRING_H
#define KESTREL_KSTRING_H

#include <stddef.h>

/* Freestanding memset/memcpy for the recovery BL (Monocypher needs them).
 * Named kstring.h so host tests can still include libc <string.h>. */

void *memset(void *dest, int value, size_t length);
void *memcpy(void *dest, const void *src, size_t length);

#endif
