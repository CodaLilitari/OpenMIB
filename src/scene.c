/* Independently check the entry list backwards from the indexed shots. */
#include "walk.h"

enum { TRANSFORM = 0x2b, TRANSFORM_BYTES = 21 };

int om_level_footer(const uint8_t *p, const om_index *idx) {
    if (p[0] != 1 || read32(p+1) != idx->start_shot / 10 ||
        p[5] || read32(p+6) != idx->start_shot) return 0;
    for (size_t j = 10; j < OM_FOOTER_BYTES; ++j) if (p[j]) return 0;
    return 1;
}

static int entries(const uint8_t *d, size_t from, size_t first, om_scene_layout *r) {
    /* The shot count follows the final transform. Require exactly one
       matching length, count and sequence of tags before the first shot. */
    for (size_t n = 1; n <= OM_MAX_SCENES && n * TRANSFORM_BYTES + 8 <= first - from; ++n) {
        size_t a = first - 8 - n * TRANSFORM_BYTES;
        if (read32(d + a) != n) continue;
        size_t j = 0;
        while (j < n && d[a + 4 + j * TRANSFORM_BYTES] == TRANSFORM) ++j;
        if (j != n) continue;
        if (r->entry_count) return 0;
        r->entry_count = n;
        r->entry_list = a;
    }
    return r->entry_count != 0;
}

const char *om_walk_scene(const uint8_t *d, size_t n, const om_index *idx,
                          size_t i, om_scene_layout *out, om_visit_range visit, void *context) {
    if (!d || !idx || !out || n > OM_MAX_FILE || n < OM_FOOTER_BYTES ||
        i >= idx->scene_count || idx->scene_count > OM_MAX_SCENES || idx->shot_count > OM_MAX_SHOTS)
        return "invalid scene arguments";
    const om_scene *s = &idx->scenes[i];
    size_t stop = i+1 < idx->scene_count ? idx->scenes[i+1].offset : n - OM_FOOTER_BYTES;
    if (stop > n - OM_FOOTER_BYTES || s->offset > stop || stop - s->offset < 5 ||
        d[s->offset] != 0x2a || read32(d + s->offset + 1) != s->id)
        return "invalid scene window";
    if (i+1 == idx->scene_count && !om_level_footer(d + stop, idx)) return "level footer differs";
    if (!s->shot_count || s->first_shot >= idx->shot_count ||
        s->shot_count > idx->shot_count - s->first_shot) return "invalid shot group";
    const om_shot *shots = &idx->shots[s->first_shot];
    om_scene_layout r = {0};
    size_t first = shots[0].offset;
    if (first < s->offset + 5 || first >= stop || read32(d + first - 4) != s->shot_count ||
        !entries(d, s->offset + 5, first, &r)) return "invalid scene entry list";
    for (size_t j = 0; j < r.entry_count; ++j) {
        size_t a = r.entry_list + 5 + j * TRANSFORM_BYTES;
        if (visit) visit(context, "SceneTransform", a, a+20);
    }
    size_t pos = first;
    for (size_t j = 0; j < s->shot_count; ++j) {
        if (pos >= stop || pos != shots[j].offset || d[pos] != 0x2c)
            return "noncontiguous shot group";
        om_shot_layout shot;
        const char *err = om_walk_shot(d, n, pos+1, stop, &shot, NULL, NULL);
        if (err) return err;
        if (shot.fields.id != shots[j].id || shot.fields.parent != s->id)
            return "shot group mismatch";
        pos = shot.end;
    }
    r.shots_end = pos;
    walker w = {{d, stop, pos}, visit, context, 0, 0};
    const char *error = om_after_shots(&w, s->id, idx->start_shot, &r);
    if (error) return error;
    if (w.s.position != stop) return "scene end differs";
    *out = r;
    return NULL;
}

const char *om_after_shots(walker *w, uint32_t id, uint32_t start_shot,
                           om_scene_layout *out) {
    const uint8_t *d = w->s.data;
    size_t pos = w->s.position, stop = w->s.length;
    /* Gallery starts in 201 even though 104 is first in file order. */
    if (id == start_shot / 10) {
        if (stop - pos < 5 || d[pos] != 1 || read32(d + pos+1) != start_shot)
            return "initial shot differs";
        out->initial = start_shot;
        pos += 5;
    } else {
        if (pos == stop || d[pos] != 0) return "unexpected initial shot";
        ++pos;
    }
    if (stop - pos < 5 || d[pos] != 0) return "unsupported light prefix";
    out->light_list = ++pos;
    out->light_count = read32(d + pos);
    pos += 4;
    if (out->light_count > (stop - pos) / 53) return "invalid light count";
    for (size_t j = 0; j < out->light_count; ++j) {
        if (pos == stop) return "missing light";
        unsigned tag = d[pos++];
        if (tag != 0x12 && tag != 0x13) return "unsupported light";
        size_t bytes = tag == 0x12 ? 52 : 68;
        if (bytes > stop - pos) return "short light";
        if (w->visit) w->visit(w->context, tag == 0x12 ? "Light" : "LightCon", pos, pos+bytes);
        pos += bytes;
    }
    out->end = w->s.position = pos;
    return NULL;
}
