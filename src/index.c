/* Original C11 reader for PC level indexes. See docs/format.md. */
#include "walk.h"
#include <string.h>

enum { HEADER_SIZE = 128, START_OFFSET = 77136, SCENE = 0x2a, SHOT = 0x2c };

static const char *classify(const uint8_t *b) {
    static const char retail[] = "\r\nGigawatt Studios\r\nMen in Black v1.00.37\r\n";
    static const char demo[] = "\r\nGigawatt Studios\r\nMen In Black v1.00.26\r\n";
    static const char saved[] = "\r\nGigawatt Studios\r\nMen in Black v1.00\r\n";
    static const char early[] = "\r\nGigawatt Studios\r\nMen In Black v1.00.22\r\n";
    static const char suffix[] = " File\r\n\r\n\x1a\0";
    static const char *const kinds[] = {
        "Game Manager", "Player", "Shot", "Item", "Weapon", "Level", "Save Game"
    };
    if (b[125] != 1 || b[126] != 0) return NULL;
    const char *prefix;
    switch (b[127]) {
        case 0: prefix = saved; break;
        case 37: prefix = retail; break;
        case 26: prefix = demo; break;
        case 22: prefix = early; break;
        default: return NULL;
    }
    size_t pos = strlen(prefix);
    if (memcmp(b, prefix, pos)) return NULL;
    for (size_t i = 0; i < sizeof kinds / sizeof *kinds; ++i) {
        size_t len = strlen(kinds[i]);
        if (memcmp(b + pos, kinds[i], len)) continue;
        if ((b[127] == 0) != (strcmp(kinds[i], "Save Game") == 0)) return NULL;
        if (b[127] == 22 && strcmp(kinds[i], "Player")) return NULL;
        if (b[127] == 26 && !strcmp(kinds[i], "Item")) return NULL;
        pos += len;
        if (memcmp(b + pos, suffix, sizeof suffix - 1)) return NULL;
        pos += sizeof suffix - 1;
        while (pos < 125) if (b[pos++] != '-') return NULL;
        return kinds[i];
    }
    return NULL;
}

/* Numeric tags alone also occur inside unrelated payloads. Require a unique
   matching parent since the last shot, plus the stored group lengths. */
static const char *begin_scene(const uint8_t *b, size_t end, uint32_t id,
                               om_index *out, size_t *declared) {
    if (out->scene_count >= OM_MAX_SCENES) return "scene limit";
    for (size_t k = 0; k < out->scene_count; ++k)
        if (out->scenes[k].id == id) return "repeated scene";
    size_t from = out->shot_count ? out->shots[out->shot_count - 1].offset + 13
                                  : START_OFFSET + 8;
    size_t parent = 0;
    for (size_t pos = from; pos + 5 <= end - 4; ++pos) {
        if (b[pos] != SCENE || read32(b + pos + 1) != id) continue;
        if (parent) return "ambiguous scene";
        parent = pos;
    }
    if (!parent) return "missing scene";
    if (!out->scene_count) *declared = read32(b + parent - 4);
    om_scene *s = &out->scenes[out->scene_count++];
    s->id = id;
    s->offset = parent;
    s->first_shot = out->shot_count;
    s->shot_count = read32(b + end - 4);
    if (!s->shot_count || s->shot_count > OM_MAX_SHOTS - out->shot_count)
        return "invalid shot count";
    return NULL;
}

const char *om_begin_index(const uint8_t *b, size_t n, om_index *out) {
    if (!b || !out || n <= HEADER_SIZE || n > OM_MAX_FILE) return "invalid file size";
    memset(out, 0, sizeof *out);
    out->kind = classify(b);
    if (!out->kind) return "unsupported header";
    out->version_patch = b[127];
    if (!strcmp(out->kind, "Shot")) {
        if (n < HEADER_SIZE + 4) return "short standalone shot ID";
        out->standalone.id = read32(b + HEADER_SIZE);
        out->standalone.offset = HEADER_SIZE;
        return NULL;
    }
    if (strcmp(out->kind, "Level")) return NULL;
    if (n < HEADER_SIZE + 10) return "short level";
    size_t name_len = 0;
    while (name_len < 8 && b[HEADER_SIZE + name_len]) {
        uint8_t c = b[HEADER_SIZE + name_len];
        if (c < 'A' || c > 'Z') return "invalid level name";
        out->level[name_len++] = (char)c;
    }
    if (!name_len || b[HEADER_SIZE + name_len]) return "invalid level name";
    return NULL;
}

const char *om_read_index(const uint8_t *b, size_t n, om_index *out) {
    const char *error = om_begin_index(b, n, out);
    if (error) return error;
    if (!strcmp(out->kind, "Save Game")) return "use the sequential walk for saves";
    if (strcmp(out->kind, "Level")) return NULL;
    if (n < START_OFFSET + 4) return "short level";
    out->start_shot = read32(b + START_OFFSET);

    size_t declared = 0;
    om_scene *scene = NULL;
    int found_start = 0;
    for (size_t pos = START_OFFSET + 4; pos + 13 <= n; ++pos) {
        if (b[pos] != SHOT) continue;
        uint32_t shot = read32(b + pos + 1), owner = read32(b + pos + 5);
        if (shot < 1000 || shot > 9999 || owner != shot / 10) continue;
        uint32_t flags = read32(b + pos + 9);
        if (flags != 1 && flags != 5 && flags != 7) return "unknown shot field";
        if (!scene || scene->id != owner) {
            if (scene && out->shot_count - scene->first_shot != scene->shot_count)
                return "incomplete scene";
            const char *err = begin_scene(b, pos, owner, out, &declared);
            if (err) return err;
            scene = &out->scenes[out->scene_count - 1];
        }
        if (out->shot_count - scene->first_shot >= scene->shot_count)
            return "extra shot";
        for (size_t i = scene->first_shot; i < out->shot_count; ++i)
            if (out->shots[i].id == shot) return "repeated shot";
        om_shot *item = &out->shots[out->shot_count++];
        item->id = shot;
        item->offset = pos;
        if (shot == out->start_shot) found_start = 1;
        pos += 12;
    }
    if (!scene || out->scene_count != declared) return "scene count mismatch";
    if (out->shot_count - scene->first_shot != scene->shot_count) return "short final scene";
    return found_start ? NULL : "start shot not indexed";
}
