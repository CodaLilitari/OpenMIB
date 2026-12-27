/* Read-only framing of the observed PC Shot records. Offsets and sizes are
   byte counts. See docs/shot-layout.md for evidence and limits. */
#include "shot_internal.h"
#include "walk.h"
#include <string.h>

const char *om_read_cel(const uint8_t *data, size_t length, size_t offset, om_cel *out) {
    if (!data || !out || length > OM_MAX_FILE || offset > length || length - offset < 29)
        return "invalid cel window";
    const uint8_t *p = data + offset;
    om_cel r = {0};
    r.id = read32(p);
    memcpy(r.name, p + 4, sizeof r.name);
    r.width = read32(p + 17);
    r.height = read32(p + 21);
    r.flag = read32(p + 25);
    *out = r;
    return NULL;
}

const char *om_read_frame(const uint8_t *data, size_t length, size_t offset, om_frame *out) {
    if (!data || !out || length > OM_MAX_FILE || offset > length || length - offset < 40)
        return "invalid frame window";
    const uint8_t *p = data + offset;
    om_frame r = {read32(p), read32(p + 8), read32(p + 12), read32(p + 20)};
    *out = r;
    return NULL;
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
            if (!skip(w, 48) || !om_script(w)) return 0;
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
            (has_script && !om_script(w)) || !skip(w, 2)) return 0;
        finish(w, "Frame2D", a);
    }
    if (!skip(w, 5)) return 0;
    finish(w, "Anim2D", start);
    return 1;
}

int om_object_2d(walker *w) {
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
        if ((tagged && !tag(w, 0x29)) || !om_object_2d(w)) return 0;
    return 1;
}

static int brain(walker *w) {
    size_t start = w->s.position;
    uint32_t n;
    if (!skip(w, 4) || !tag(w, 1) || !om_object_2d(w) || !count(w, &n, 65)) return 0;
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
    walker w = {{data, limit, r.fields.prefix_end}, visit, context, 0, 0};
    if (!om_script(&w)) return "unsupported entry script";
    r.exit_start = w.s.position;
    if (!om_script(&w)) return "unsupported exit script";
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
