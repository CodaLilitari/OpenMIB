#ifndef OPENMIB_WALK_H
#define OPENMIB_WALK_H
#include "openmib.h"
#include "le.h"

typedef struct {
    om_stream s;
    om_visit_range visit;
    void *context;
    int scene;
    size_t commands;
} walker;

static inline int skip(walker *w, size_t n) {
    if (n > w->s.length - w->s.position) return 0;
    w->s.position += n;
    return 1;
}

static inline int tag(walker *w, unsigned value) {
    uint8_t got;
    return om_read_bytes(&w->s, &got, 1) && got == value;
}

static inline int word(walker *w, uint32_t *v) {
    uint8_t bytes[4];
    if (!om_read_bytes(&w->s, bytes, 4)) return 0;
    *v = read32(bytes);
    return 1;
}

/* Reject impossible counts before looping. Never multiply by an input count. */
static inline int count(walker *w, uint32_t *v, size_t least) {
    return word(w, v) && *v <= (w->s.length - w->s.position) / least;
}

static inline void finish(walker *w, const char *kind, size_t start) {
    if (w->visit) w->visit(w->context, kind, start, w->s.position);
}

int om_script(walker *w);
int om_abort_condition(walker *w);
#endif
