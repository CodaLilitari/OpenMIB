/* Forward-only framing for the observed PC files. The search-based index
   is a separate measurement. Never use it to delimit a record here. */
#include "walk.h"
#include <string.h>

static int fixed_list(walker *w, uint8_t marker, size_t body, const char *kind) {
    uint32_t n;
    if (!count(w, &n, body + 1)) return 0;
    for (uint32_t j = 0; j < n; ++j) {
        if (!tag(w, marker) || !skip(w, body)) return 0;
        size_t base = w->s.position - body;
        /* Only the common part has a separately observed Movie return.
           A level record includes nine more bytes naming an agent. */
        if (w->visit && marker == 0x19) w->visit(w->context, "Movie", base, base + 62);
        if (w->visit && marker == 0x1c) w->visit(w->context, "Sound", base, base + 36);
        finish(w, kind, base);
    }
    return 1;
}

static int image(walker *w, int optional) {
    uint8_t type;
    if (!om_read_bytes(&w->s, &type, 1)) return 0;
    if (!type) return optional;
    return type == 0x29 && om_object_2d(w);
}

static const char *manager(walker *w, om_file_layout *r) {
    if (!tag(w, 0) || !tag(w, 0) ||
        !fixed_list(w, 0x15, 62, "Movie") || !fixed_list(w, 0x0a, 57, "Font"))
        return "invalid manager lists";
    uint32_t marker;
    if (!word(w, &marker) || marker || !image(w, 0)) return "invalid first manager image";
    r->second_image = w->s.position;
    if (!image(w, 0)) return "invalid second manager image";
    r->second_image_end = w->s.position;
    /* Two short names and the palette region. All three managers contain
       exactly five effect objects and a final zero byte. */
    if (!skip(w, 18 + 978)) return "short manager palette";
    finish(w, "Palette", w->s.position - 978);
    for (unsigned i = 0; i < 5; ++i) {
        if (!tag(w, 0x16) || !om_object(w)) return "invalid manager effect";
    }
    return tag(w, 0) ? NULL : "invalid manager end";
}

/* Save files from the fixed-step test have three counted audio lists.
   All compiled levels have three zero counts at this position. A populated
   slot calls the separate Sound reader before its remaining fields. */
static int sound_state(walker *w, int saved) {
    size_t start = w->s.position;
    for (unsigned j = 0; j < 3; ++j) {
        uint32_t n;
        if (!count(w, &n, j ? 55 : 2) || (!saved && n)) return 0;
        for (uint32_t i = 0; i < n; ++i) {
            if (!j) {
                /* Empty slots stop at the flag. New York saves also
                   contain a populated slot with 12 more transfers. */
                uint8_t populated;
                if (!tag(w, 0x1f) || !om_read_bytes(&w->s, &populated, 1) ||
                    populated > 1) return 0;
                if (populated) {
                    size_t sound = w->s.position;
                    if (!skip(w, 32 + 4)) return 0;
                    finish(w, "Sound", sound);
                    if (!skip(w, 1 + 3*4 + 32 + 3*4 + 13)) return 0;
                }
            } else if (!tag(w, 0x1d) || !skip(w, 54)) return 0;
        }
    }
    finish(w, "SoundMgr", start);
    return 1;
}

static const char *tables(walker *w, om_index *idx, om_level_tables *t, int saved) {
    /* Never return the ten-byte save title or the following opaque data.
       The embedded player supplies the shot for either file type. */
    if (!skip(w, 10 + 76800) || !tag(w, 0x18)) return "missing embedded player";
    t->player = w->s.position;
    if (!om_player(w)) return "invalid embedded player";
    const uint8_t *placement = w->s.data + t->player + 196;
    if (placement[0] != 1) return "missing player start";
    idx->start_shot = read32(placement + 1);
    t->globals = w->s.position;
    if (!fixed_list(w, '#', 36, "Variable")) return "invalid global variables";
    t->global_scripts = w->s.position;
    if (!om_script_list(w)) return "invalid global scripts";
    t->movies = w->s.position;
    if (!fixed_list(w, 0x19, 71, "PlayerMovie")) return "invalid global movies";
    if (!sound_state(w, saved)) return "invalid sound manager";
    if (!skip(w, 9)) return "short global level name";
    if (saved) {
        const uint8_t *name = w->s.data + w->s.position - 9;
        size_t i = 0;
        while (i < 8 && name[i]) {
            if (name[i] < 'A' || name[i] > 'Z') return "invalid saved level name";
            idx->level[i] = (char)name[i];
            ++i;
        }
        if (!i || name[i]) return "invalid saved level name";
    }
    t->palette = w->s.position;
    if (!skip(w, 32 + 978) ||
        memcmp(w->s.data + t->palette, idx->level, strlen(idx->level) + 1))
        return "invalid level name or palette";
    finish(w, "Palette", t->palette + 32);
    t->variables = w->s.position;
    if (!fixed_list(w, '#', 36, "Variable")) return "invalid level variables";
    t->scripts = w->s.position;
    if (!om_script_list(w)) return "invalid level scripts";
    t->sounds = w->s.position;
    if (!fixed_list(w, 0x1c, 50, "SoundStatic")) return "invalid level sounds";
    t->loading = w->s.position;
    if (!image(w, 1)) return "invalid loading image";
    t->intro = w->s.position;
    if (!fixed_list(w, 0x19, 71, "PlayerMovie")) return "invalid introduction list";
    t->outro = w->s.position;
    if (!fixed_list(w, 0x19, 71, "PlayerMovie")) return "invalid ending list";
    t->third = w->s.position;
    uint32_t last;
    if (!word(w, &last) || last) return "unsupported third movie field";
    t->scenes = w->s.position;
    return NULL;
}

static const char *scene(walker *w, om_index *idx, int *found) {
    om_scene *s = &idx->scenes[idx->scene_count];
    s->offset = w->s.position;
    if (!tag(w, 0x2a) || !word(w, &s->id)) return "invalid scene tag or ID";
    for (size_t j = 0; j < idx->scene_count; ++j)
        if (idx->scenes[j].id == s->id) return "repeated scene";
    ++idx->scene_count;
    om_scene_prefix prefix;
    const char *error = om_walk_scene_prefix(w->s.data, w->s.length, w->s.position,
                                             w->s.length, &prefix, NULL, NULL);
    if (error) return error;
    w->s.position = prefix.end;
    uint32_t n;
    if (!count(w, &n, 21) || !n || n > OM_MAX_SCENES) return "invalid entry count";
    for (uint32_t j = 0; j < n; ++j)
        if (!tag(w, 0x2b) || !skip(w, 20)) return "invalid entry transform";
    if (!count(w, &n, 13) || !n || n > OM_MAX_SHOTS - idx->shot_count)
        return "invalid shot count";
    s->first_shot = idx->shot_count;
    s->shot_count = n;
    for (uint32_t k = 0; k < n; ++k) {
        om_shot *shot = &idx->shots[idx->shot_count];
        shot->offset = w->s.position;
        if (!tag(w, 0x2c)) return "missing shot tag";
        om_shot_layout body;
        error = om_walk_shot(w->s.data, w->s.length, w->s.position,
                             w->s.length, &body, NULL, NULL);
        if (error) return error;
        if (body.fields.parent != s->id) return "wrong scene for shot";
        shot->id = body.fields.id;
        for (size_t j = s->first_shot; j < idx->shot_count; ++j)
            if (idx->shots[j].id == shot->id) return "repeated shot";
        ++idx->shot_count;
        if (shot->id == idx->start_shot) *found = 1;
        w->s.position = body.end;
    }
    om_scene_layout tail = {0};
    return om_after_shots(w, s->id, idx->start_shot, &tail);
}

static const char *level(walker *w, om_file_layout *r) {
    om_index *idx = &r->index;
    int saved = !strcmp(idx->kind, "Save Game");
    const char *error = tables(w, idx, &r->tables, saved);
    if (error) return error;
    uint32_t n;
    if (!count(w, &n, 5) || !n || n > OM_MAX_SCENES) return "invalid scene count";
    /* The separate scene and shot APIs already report all nested ranges. */
    om_visit_range visit = w->visit;
    w->visit = NULL;
    int found = 0;
    for (uint32_t k = 0; k < n; ++k) {
        error = scene(w, idx, &found);
        if (error) return error;
    }
    if (!found) return "start shot not indexed";
    size_t start = w->s.position;
    if (!skip(w, OM_FOOTER_BYTES) || !om_level_footer(w->s.data + start, idx))
        return "invalid level footer";
    w->visit = visit;
    finish(w, "Level", r->tables.palette);
    finish(w, "Game", saved ? r->tables.player - 1 : 128);
    return NULL;
}

const char *om_walk_file(const uint8_t *data, size_t length, om_file_layout *out,
                         om_visit_range visit, void *context) {
    if (!out) return "missing file layout output";
    om_file_layout r = {0};
    const char *error = om_begin_index(data, length, &r.index);
    if (error) return error;
    const char *kind = r.index.kind;
    walker w = {{data, length, 128}, visit, context, 1, 0};
    if (!strcmp(kind, "Level") || !strcmp(kind, "Save Game")) {
        error = level(&w, &r);
    } else if (!strcmp(kind, "Shot")) {
        om_shot_layout shot;
        error = om_walk_shot(data, length, w.s.position, length, &shot, NULL, NULL);
        if (!error) w.s.position = shot.end;
    } else if (!strcmp(kind, "Game Manager")) {
        error = manager(&w, &r);
    } else if (!strcmp(kind, "Player")) {
        if (!om_player(&w)) return "invalid player";
    } else if (!strcmp(kind, "Item")) {
        if (!tag(&w, 0x0f) || !om_item(&w)) return "invalid item";
    } else if (!strcmp(kind, "Weapon")) {
        if (!tag(&w, 0x24) || !om_weapon(&w)) return "invalid weapon";
    } else return "unsupported file type";
    if (error) return error;
    r.end = w.s.position;
    if (r.end != length) return "trailing bytes after file";
    *out = r;
    return NULL;
}
