/* Read-only framing of the observed PC Shot records. Offsets and sizes are
   byte counts. See docs/shot-layout.md for evidence and limits. */
#include "shot_internal.h"
#include "le.h"

typedef struct {
    om_stream s;
    om_visit_range visit;
    void *context;
} walker;

static int skip(walker *w, size_t n) {
    if (n > w->s.length - w->s.position) return 0;
    w->s.position += n;
    return 1;
}

static int tag(walker *w, unsigned value) {
    uint8_t got;
    return om_read_bytes(&w->s, &got, 1) && got == value;
}

static int word(walker *w, uint32_t *v) {
    uint8_t bytes[4];
    if (!om_read_bytes(&w->s, bytes, 4)) return 0;
    *v = read32(bytes);
    return 1;
}

/* Reject impossible counts before looping. Never multiply by an input count. */
static int count(walker *w, uint32_t *v, size_t least) {
    return word(w, v) && *v <= (w->s.length - w->s.position) / least;
}

static void finish(walker *w, const char *kind, size_t start) {
    if (w->visit) w->visit(w->context, kind, start, w->s.position);
}

static int expression(walker *w, unsigned depth) {
    uint32_t kind;
    if (depth >= 32 || !word(w, &kind)) return 0;
    switch (kind) {
    case 1: return skip(w, 4);
    case 2: case 5: return skip(w, 33);
    case 3:
        if (!word(w, &kind) || kind != 12) return 0;
        break;
    case 12: case 16: case 17: case 18: case 19: case 20: case 21:
    case 22: case 23: case 25: case 27: case 28: case 29: case 32:
        break;
    default: return 0;
    }
    return expression(w, depth + 1) && expression(w, depth + 1);
}

static int command(walker *w) {
    uint32_t op;
    if (!word(w, &op)) return 0;
    switch (op) {
    case 2: case 7: case 8: case 37: return expression(w, 0);
    case 3: case 4: case 5: case 6: case 9: case 10: return 1;
    case 12: return skip(w, 81);
    case 13: return skip(w, 34);
    case 29: return skip(w, 272);
    case 30: return skip(w, 16) && expression(w, 0);
    case 36: return skip(w, 256);
    default: return 0;
    }
}

static int script(walker *w) {
    size_t start = w->s.position;
    uint32_t marker, n;
    if (!skip(w, 32) || !word(w, &marker) || marker != 1 || !count(w, &n, 4)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        size_t a = w->s.position;
        if (!command(w)) return 0;
        finish(w, "Command", a);
    }
    finish(w, "Script", start);
    return 1;
}

static int triggers(walker *w) {
    uint32_t n;
    if (!count(w, &n, 153)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        if (!tag(w, 0x22)) return 0;
        size_t a = w->s.position;
        uint32_t m;
        if (!skip(w, 136) || !count(w, &m, 88)) return 0;
        for (uint32_t j = 0; j < m; ++j)
            if (!skip(w, 48) || !script(w)) return 0;
        if (!skip(w, 12)) return 0;
        finish(w, "Trigger", a);
    }
    return 1;
}

static int animation(walker *w) {
    size_t start = w->s.position;
    uint32_t n;
    if (!skip(w, 16) || !count(w, &n, 41)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        if (!tag(w, 0x28)) return 0;
        size_t a = w->s.position;
        uint8_t has_script;
        if (!skip(w, 37) || !om_read_bytes(&w->s, &has_script, 1) || has_script > 1 ||
            (has_script && !script(w)) || !skip(w, 2)) return 0;
        finish(w, "Frame2D", a);
    }
    if (!skip(w, 5)) return 0;
    finish(w, "Anim2D", start);
    return 1;
}

static int object(walker *w) {
    size_t start = w->s.position;
    uint32_t n;
    if (!skip(w, 4) || !count(w, &n, 30)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        if (!tag(w, 0x27)) return 0;
        size_t a = w->s.position;
        if (!skip(w, 29)) return 0;
        finish(w, "Cel2D", a);
    }
    if (!count(w, &n, 26)) return 0;
    for (uint32_t i = 0; i < n; ++i)
        if (!tag(w, 0x26) || !animation(w)) return 0;
    if (!skip(w, 5)) return 0;
    finish(w, "Object2D", start);
    return 1;
}

static int objects(walker *w, int tagged) {
    uint32_t n;
    if (!count(w, &n, tagged ? 18 : 17)) return 0;
    for (uint32_t i = 0; i < n; ++i)
        if ((tagged && !tag(w, 0x29)) || !object(w)) return 0;
    return 1;
}

static int brain(walker *w) {
    size_t start = w->s.position;
    uint32_t n;
    if (!skip(w, 4) || !tag(w, 1) || !object(w) || !count(w, &n, 65)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        if (!tag(w, 7)) return 0;
        size_t a = w->s.position;
        if (!skip(w, 40) || !objects(w, 1) || !skip(w, 20)) return 0;
        finish(w, "Control", a);
    }
    /* One measured textbox in the linked levels. Its contents remain opaque. */
    if (!count(w, &n, 1010) || n > 1) return 0;
    if (n) {
        if (!tag(w, 0x21)) return 0;
        size_t a = w->s.position;
        if (!skip(w, 1009)) return 0;
        finish(w, "TextBox", a);
    }
    if (!count(w, &n, 51)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        if (!tag(w, 0x1c)) return 0;
        size_t a = w->s.position;
        if (!skip(w, 50)) return 0;
        finish(w, "SoundStatic", a);
    }
    finish(w, "Brain", start);
    return 1;
}

const char *om_walk_shot(const uint8_t *data, size_t length, size_t id_offset,
                         size_t limit, om_shot_layout *out, om_visit_range visit, void *context) {
    om_shot_layout r = {0};
    if (!out) return "missing shot layout output";
    const char *err = om_shot_prefix(data, length, id_offset, limit, &r.fields);
    if (err) return err;
    walker w = {{data, limit, r.fields.prefix_end}, visit, context};
    if (!script(&w)) return "unsupported entry script";
    r.exit_start = w.s.position;
    if (!script(&w)) return "unsupported exit script";
    r.trigger_start = w.s.position;
    if (!triggers(&w)) return "unsupported trigger list";
    for (size_t i = 0; i < 2; ++i) {
        r.object_starts[i] = w.s.position;
        if (!objects(&w, 0)) return "unsupported object list";
    }
    err = om_shot_camera(&w.s, &r.fields);
    if (err) return err;
    if (r.fields.tail && !brain(&w)) return "unsupported brain";
    r.end = w.s.position;
    *out = r;
    return NULL;
}
