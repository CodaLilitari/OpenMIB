#include "shot_internal.h"
#include "le.h"

/* Match only the two forms measured on the pinned PC data. Keep float
   comparisons bit-exact and independent of host floating-point settings. */
static int camera_shape(const uint8_t *p) {
    if (p[40] > 1) return 0;
    uint32_t last = read32(p + 36);
    if (last == 0xbf800000u) {
        for (size_t i = 0; i < 36; ++i) if (p[i]) return 0;
        return 1;
    }
    if (last == 0 || last > 0x3f800000u || read32(p + 24) != 0 ||
        read32(p + 28) != 0x3f800000u || read32(p + 32) != 0) return 0;
    for (size_t i = 0; i < 24; i += 4)
        if ((read32(p + i) & 0x7f800000u) == 0x7f800000u) return 0;
    return 1;
}

static int next_word(om_stream *s, uint32_t *value) {
    uint8_t bytes[4];
    if (!om_read_bytes(s, bytes, sizeof bytes)) return 0;
    *value = read32(bytes);
    return 1;
}

const char *om_shot_prefix(const uint8_t *data, size_t length, size_t id_offset,
                           size_t limit, om_shot_detail *out) {
    if (!out || !data || length > OM_MAX_FILE || id_offset > limit || limit > length)
        return "invalid shot window";
    om_stream s = {data, limit, id_offset};
    om_shot_detail r = {0};
    if (!next_word(&s, &r.id) || !next_word(&s, &r.parent) || !next_word(&s, &r.flags))
        return "short shot prefix";
    if (r.id < 1000 || r.id > 9999 || r.parent != r.id / 10)
        return "unexpected shot parent";
    if (r.flags != 1 && r.flags != 5 && r.flags != 7) return "unknown shot field";
    r.prefix_end = s.position;
    *out = r;
    return NULL;
}

const char *om_shot_camera(om_stream *s, om_shot_detail *r) {
    if (s->position > s->length || s->length - s->position < 41 ||
        !camera_shape(s->data + s->position))
        return "unsupported camera at computed position";
    r->camera_offset = s->position;
    for (size_t i = 0; i < OM_CAMERA_WORDS; ++i)
        if (!next_word(s, &r->words[i])) return "short camera";
    if (!om_read_bytes(s, &r->tail, 1)) return "missing camera marker";
    r->after = s->position;
    return NULL;
}

const char *om_read_shot(const uint8_t *data, size_t length, size_t id_offset,
                         size_t limit, om_shot_detail *out) {
    om_shot_detail r;
    if (!out) return "invalid shot window";
    const char *err = om_shot_prefix(data, length, id_offset, limit, &r);
    if (err) return err;
    for (size_t k = r.prefix_end; k + 41 <= limit; ++k) {
        if (!camera_shape(data + k)) continue;
        if (r.camera_offset) return "ambiguous camera";
        r.camera_offset = k;
    }
    if (!r.camera_offset) return "no supported camera";
    om_stream s = {data, limit, r.camera_offset};
    err = om_shot_camera(&s, &r);
    if (err) return err;
    *out = r;
    return NULL;
}
