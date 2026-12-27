/* Read the variable-length data between a scene ID and its entry list.
   Only measured tag combinations are supported. Long fixed bodies are
   opaque and the walker has no dependency on guest objects or code. */
#include "walk.h"
#include <string.h>

const char *om_read_icon(const uint8_t *data, size_t length, size_t offset, om_icon *out) {
    if (!data || !out || length > OM_MAX_FILE || offset > length || length - offset < 37)
        return "invalid icon window";
    const uint8_t *p = data + offset;
    om_icon r = {0};
    memcpy(r.name, p + 4, sizeof r.name);
    r.width = read32(p + 17);
    r.height = read32(p + 21);
    r.flag = read32(p + 25);
    r.x = read32(p + 29);
    r.y = read32(p + 33);
    *out = r;
    return NULL;
}

const char *om_read_weapon_settings(const uint8_t *data, size_t length, size_t offset,
                                    om_weapon_settings *out) {
    if (!data || !out || length > OM_MAX_FILE || offset > length || length - offset < 54)
        return "invalid weapon settings window";
    const uint8_t *p = data + offset;
    om_weapon_settings v = {0};
    v.ammo = read32(p);
    v.maximum = read32(p + 4);
    v.kickback_bits = read32(p + 8);
    v.byte_a = p[12];
    v.byte_b = p[13];
    v.variation = read32(p + 14);
    v.field18 = read32(p + 18);
    memcpy(v.effect, p + 22, sizeof v.effect);
    *out = v;
    return NULL;
}

static int optional_block(walker *w, size_t bytes) {
    uint8_t marker;
    return om_read_bytes(&w->s, &marker, 1) &&
           (!marker || (marker == 1 && skip(w, bytes)));
}

static int optional_script(walker *w) {
    uint8_t marker;
    return om_read_bytes(&w->s, &marker, 1) &&
           (!marker || (marker == 0x1a && om_script(w)));
}

/* Each tagged object script has a second count for abort clauses. */
int om_script_list(walker *w) {
    uint32_t n;
    if (!count(w, &n, 45)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        if (!tag(w, 0x1b)) return 0;
        size_t a = w->s.position;
        uint32_t m;
        if (!om_script(w) || !count(w, &m, 41)) return 0;
        for (uint32_t j = 0; j < m; ++j)
            if (!om_abort_condition(w)) return 0;
        finish(w, "ScrptObj", a);
    }
    return 1;
}

static int animation(walker *w) {
    size_t a = w->s.position;
    uint32_t n;
    if (!skip(w, 25)) return 0;
    for (unsigned i = 0; i < 20; ++i)
        if (!optional_script(w)) return 0;
    if (!skip(w, 17) || !word(w, &n) || n > 1 || (n && !skip(w, 12))) return 0;
    finish(w, "Anim", a);
    return 1;
}

int om_object(walker *w) {
    size_t a = w->s.position;
    if (!skip(w, 72)) return 0;
    finish(w, "Element", a);
    if (!skip(w, 124) || !optional_block(w, 4) || !om_script_list(w) || !optional_block(w, 33))
        return 0;
    uint32_t n;
    if (!skip(w, 4415) || !count(w, &n, 66)) return 0;
    for (uint32_t i = 0; i < n; ++i)
        if (!animation(w)) return 0;
    if (!optional_block(w, 8) || !tag(w, 0x14)) return 0;
    size_t model = w->s.position;
    if (!skip(w, 32)) return 0;
    finish(w, "Model", model);
    if (!skip(w, 5)) return 0;
    finish(w, "Object", a);
    return 1;
}

int om_item(walker *w) {
    size_t a = w->s.position;
    if (!om_object(w)) return 0;
    for (unsigned j = 0; j < 2; ++j) {
        uint8_t marker;
        if (!om_read_bytes(&w->s, &marker, 1)) return 0;
        if (marker) {
            size_t b = w->s.position;
            if (marker != 0x2d || !skip(w, 37)) return 0;
            finish(w, "Sprite2D", b);
        }
    }
    if (!skip(w, 32)) return 0;
    finish(w, "Item", a);
    return 1;
}

int om_weapon(walker *w) {
    size_t a = w->s.position;
    if (!om_item(w) || !skip(w, 54)) return 0;
    size_t b = w->s.position;
    if (!skip(w, 36)) return 0;
    finish(w, "Sound", b);
    if (!skip(w, 14)) return 0;
    finish(w, "SoundStatic", b);
    b = w->s.position;
    if (!skip(w, 36)) return 0;
    finish(w, "Sound", b);
    if (!skip(w, 14) || !tag(w, 0x0f) || !om_item(w)) return 0;
    finish(w, "Weapon", a);
    return 1;
}

static int pickup(walker *w, uint8_t type) {
    size_t a = w->s.position;
    if (type != 0x04 && type != 0x0d && type != 0x0f) return 0;
    if (!om_item(w)) return 0;
    if (type == 0x0f) return 1;
    if (!skip(w, type == 0x04 ? 36 : 4)) return 0;
    finish(w, type == 0x04 ? "Ammo" : "Health", a);
    return 1;
}

static int actor_inventory(walker *w) {
    uint32_t n;
    if (!count(w, &n, 4416)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        uint8_t type;
        if (!om_read_bytes(&w->s, &type, 1) || !pickup(w, type)) return 0;
    }
    if (!count(w, &n, 8832)) return 0;
    for (uint32_t i = 0; i < n; ++i)
        if (!tag(w, 0x24) || !om_weapon(w)) return 0;
    return skip(w, 96);
}

/* The observed Player payload adds a 46-byte tail to an actor body.
   Standalone players have no outer tag. Levels prefix this body with 0x18. */
int om_player(walker *w) {
    size_t a = w->s.position;
    if (!om_object(w) || !skip(w, 84)) return 0;
    finish(w, "Creature", a);
    if (!actor_inventory(w)) return 0;
    finish(w, "Actor", a);
    if (!skip(w, 46)) return 0;
    finish(w, "Player", a);
    return 1;
}

static int member(walker *w) {
    uint8_t type;
    if (!om_read_bytes(&w->s, &type, 1)) return 0;
    if (type == 0x24) return om_weapon(w);
    if (type != 0x03 && type != 0x08 && type != 0x17) return pickup(w, type);
    size_t a = w->s.position;
    if (!om_object(w) || !skip(w, 84)) return 0;
    finish(w, "Creature", a);
    if (type == 0x03) {
        if (!actor_inventory(w)) return 0;
        finish(w, "Actor", a);
    } else if (type == 0x17) {
        finish(w, "Platform", a);
    }
    return 1;
}

const char *om_walk_scene_prefix(const uint8_t *data, size_t length, size_t start,
                                 size_t limit, om_scene_prefix *out,
                                 om_visit_range visit, void *context) {
    if (!data || !out || length > OM_MAX_FILE || limit > length || start > limit)
        return "invalid scene prefix arguments";
    walker w = {{data, limit, start}, visit, context, 1, 0};
    om_scene_prefix r = {0};
    uint32_t n;
    if (!om_script_list(&w)) return "invalid scene scripts";
    if (!word(&w, &n) || n != 3) return "unsupported scene header";
    for (unsigned j = 0; j < 13; ++j)
        if (!tag(&w, 0)) return "unsupported scene header";
    r.enter = w.s.position;
    if (!optional_script(&w)) return "invalid first scene script";
    r.leave = w.s.position;
    if (!optional_script(&w)) return "invalid second scene script";
    r.population = w.s.position;
    if (!count(&w, &n, 4416)) return "invalid scene population";
    r.count = n;
    for (uint32_t j = 0; j < n; ++j)
        if (!member(&w)) return "unsupported scene member";
    r.commands = w.commands;
    r.end = w.s.position;
    *out = r;
    return NULL;
}
