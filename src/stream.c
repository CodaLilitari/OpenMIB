#include "openmib.h"
#include <string.h>

int om_read_bytes(om_stream *s, void *dest, size_t count) {
    if (!s || s->position > s->length || count > s->length - s->position) return 0;
    if (!count) return 1;
    if (!s->data || !dest) return 0;
    memmove(dest, s->data + s->position, count);
    s->position += count;
    return 1;
}
