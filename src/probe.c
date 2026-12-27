#include "openmib.h"
#include "le.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

static void print_index(const om_index *idx) {
    printf("{\"kind\":\"%s\",\"version\":\"1.00", idx->kind);
    if (idx->version_patch) printf(".%02u", (unsigned)idx->version_patch);
    printf("\"");
    if (idx->standalone.offset) {
        printf(",\"id\":%" PRIu32 ",\"offset\":%zu",
               idx->standalone.id, idx->standalone.offset);
    }
    if (idx->scene_count) {
        printf(",\"level\":\"%s\",\"start\":%" PRIu32 ",\"scenes\":[",
               idx->level, idx->start_shot);
        for (size_t i = 0; i < idx->scene_count; ++i) {
            const om_scene *s = &idx->scenes[i];
            printf("%s{\"id\":%" PRIu32 ",\"offset\":%zu,\"shots\":[",
                   i ? "," : "", s->id, s->offset);
            for (size_t k = 0; k < s->shot_count; ++k) {
                const om_shot *shot = &idx->shots[s->first_shot + k];
                printf("%s{\"id\":%" PRIu32 ",\"offset\":%zu}",
                       k ? "," : "", shot->id, shot->offset);
            }
            printf("]}");
        }
        printf("]");
    }
    printf("}");
}

static void print_range(void *ctx, const char *name, size_t start, size_t end) {
    int *comma = ctx;
    printf("%s[\"%s\",%zu,%zu]", *comma ? "," : "", name, start, end);
    *comma = 1;
}

typedef struct {
    const uint8_t *data;
    size_t size;
    int comma, failed;
} icon_output;

/* Group by the enclosing Object2D terminator. Keep strings out of the
   report. An authoring tool can read a bounded filename at cel offset + 4. */
static void print_layer(void *ctx, const char *kind, size_t a, size_t b) {
    icon_output *out = ctx;
    const char *comma = out->comma ? "," : "";
    if (!strcmp(kind, "Cel2D")) {
        om_cel v;
        if (b - a != 29 || om_read_cel(out->data, out->size, a, &v)) {
            out->failed = 1;
            return;
        }
        printf("%s[\"cel\",%zu,%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 "]",
               comma, a, v.id, v.width, v.height, v.flag);
    } else if (!strcmp(kind, "Frame2D")) {
        om_frame v;
        if (b - a < 40 || om_read_frame(out->data, out->size, a, &v)) {
            out->failed = 1;
            return;
        }
        printf("%s[\"frame\",%zu,%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 "]",
               comma, a, v.id, v.x, v.y, v.selector);
    } else if (!strcmp(kind, "Object2D")) {
        printf("%s[\"object\",%zu]", comma, a);
    } else return;
    out->comma = 1;
}

static uint64_t fingerprint(const uint8_t *bytes, size_t length) {
    uint64_t key = UINT64_C(14695981039346656037);
    for (size_t i = 0; i < length; ++i)
        key = (key ^ bytes[i]) * UINT64_C(1099511628211);
    return key;
}

static void print_icon(void *ctx, const char *name, size_t a, size_t b) {
    if (strcmp(name, "Sprite2D")) return;
    icon_output *out = ctx;
    om_icon v;
    if (b-a != 37 || om_read_icon(out->data, out->size, a, &v)) {
        out->failed = 1;
        return;
    }
    uint64_t key = fingerprint(v.name, sizeof v.name);
    printf("%s[%zu,\"%016" PRIx64 "\",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 "]",
           out->comma ? "," : "", a, key, v.width, v.height, v.flag, v.x, v.y);
    out->comma = 1;
}

typedef struct {
    const uint8_t *data;
    size_t size;
    size_t first, at, second, end;
    int comma, failed;
} weapon_output;

static void print_weapon(void *ctx, const char *name, size_t a, size_t b) {
    weapon_output *out = ctx;
    /* The callback order is postorder. A Weapon ends with its second Item.
       Bind both ends so a prior unrelated Item cannot provide the settings. */
    if (!strcmp(name, "Item")) {
        out->first = out->second;
        out->at = out->end;
        out->second = a;
        out->end = b;
        return;
    }
    if (strcmp(name, "Weapon")) return;
    om_weapon_settings v;
    uint8_t encoded[54];
    if (a != out->first || b != out->end || out->at <= a || out->second < out->at ||
        out->second - out->at != 155 ||
        om_read_weapon_settings(out->data, out->size, out->at, &v) ||
        om_write_weapon_settings(encoded, sizeof encoded, 0, &v) ||
        memcmp(encoded, out->data + out->at, sizeof encoded)) {
        out->failed = 1;
        return;
    }
    printf("%s[%zu,%zu,%zu,%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%u,%u,%" PRIu32
           ",%" PRIu32 ",\"%016" PRIx64 "\"]", out->comma ? "," : "", a, out->at, b,
           v.ammo, v.maximum, v.kickback_bits, (unsigned)v.byte_a, (unsigned)v.byte_b,
           v.variation, v.field18, fingerprint(v.effect, sizeof v.effect));
    out->comma = 1;
}

static const char *inventory(const uint8_t *p, size_t n, om_file_layout *r,
                             om_visit_range visit, void *ctx) {
    const char *err = om_walk_file(p, n, r, visit, ctx);
    if (err) return err;
    for (size_t i = 0; i < r->index.scene_count; ++i) {
        om_scene_prefix area;
        err = om_walk_scene_prefix(p, n, r->index.scenes[i].offset + 5, n, &area, visit, ctx);
        if (err) return err;
    }
    return NULL;
}

static const char *walk_file(const uint8_t *p, size_t n) {
    om_file_layout r;
    const char *err = om_walk_file(p, n, &r, NULL, NULL);
    if (err) return err;
    printf("{\"end\":%zu,\"index\":", r.end);
    print_index(&r.index);
    if (r.index.scene_count) {
        const om_level_tables *t = &r.tables;
        printf(",\"tables\":{\"player\":%zu,\"globals\":%zu,\"global_scripts\":%zu,"
               "\"movies\":%zu,\"palette\":%zu,\"variables\":%zu,\"scripts\":%zu,"
               "\"sounds\":%zu,\"loading\":%zu,\"intro\":%zu,\"outro\":%zu,"
               "\"third\":%zu,\"scenes\":%zu}", t->player, t->globals, t->global_scripts,
               t->movies, t->palette, t->variables, t->scripts, t->sounds, t->loading,
               t->intro, t->outro, t->third, t->scenes);
    }
    if (r.second_image)
        printf(",\"second_image\":[%zu,%zu]", r.second_image, r.second_image_end);
    /* The buffer is immutable. Emit ranges only after the entire walk passed. */
    printf(",\"ranges\":[");
    int comma = 0;
    err = om_walk_file(p, n, &r, print_range, &comma);
    if (err) return err;
    /* Stream file and scene icon values in order. No asset names or
       arbitrary strings are copied to JSON. The file already passed. */
    printf("],\"icons\":[");
    icon_output out = {p, n, 0, 0};
    err = inventory(p, n, &r, print_icon, &out);
    if (err) return err;
    if (out.failed) return "inconsistent icon range";
    printf("],\"weapons\":[");
    weapon_output weapons = {p, n, 0, 0, 0, 0, 0, 0};
    err = inventory(p, n, &r, print_weapon, &weapons);
    if (err) return err;
    if (weapons.failed) return "inconsistent weapon range";
    puts("]}");
    return NULL;
}

static const char *details(const uint8_t *p, size_t n, const om_index *idx, int layout) {
    om_shot_layout records[OM_MAX_SHOTS];
    size_t count = idx->standalone.offset ? 1 : idx->shot_count;
    if (!count) return "no shot data";
    size_t scene = 0;
    for (size_t k = 0; k < count; ++k) {
        size_t start = idx->standalone.offset, stop = n;
        if (!start) {
            start = idx->shots[k].offset + 1;
            if (k + 1 < count) stop = idx->shots[k + 1].offset;
            if (scene + 1 < idx->scene_count && idx->scenes[scene + 1].first_shot == k + 1)
                stop = idx->scenes[++scene].offset;
        }
        const char *err = layout ? om_walk_shot(p, n, start, stop, &records[k], NULL, NULL) :
                                   om_read_shot(p, n, start, stop, &records[k].fields);
        if (err) {
            fprintf(stderr, "ID at byte %zu: ", start);
            return err;
        }
    }
    /* Do not emit a partial JSON document if a later shot is unsupported. */
    printf("[");
    for (size_t k = 0; k < count; ++k) {
        const om_shot_layout *row = &records[k];
        const om_shot_detail *r = &row->fields;
        printf("%s{\"id\":%" PRIu32 ",\"parent\":%" PRIu32 ",\"flags\":%" PRIu32
               ",\"prefix_end\":%zu,\"camera\":%zu,\"words\":[",
               k ? "," : "", r->id, r->parent, r->flags, r->prefix_end, r->camera_offset);
        for (size_t j = 0; j < OM_CAMERA_WORDS; ++j)
            printf("%s%" PRIu32, j ? "," : "", r->words[j]);
        printf("],\"tail\":%u,\"after\":%zu", (unsigned)r->tail, r->after);
        if (layout == 2) {
            printf(",\"layers\":[");
            icon_output out = {p, n, 0, 0};
            om_shot_layout again;
            const char *err = om_walk_shot(p, n, r->prefix_end - 12, row->end,
                                            &again, print_layer, &out);
            if (err) return err;
            if (out.failed) return "inconsistent layer range";
            printf("]");
        } else if (layout) {
            printf(",\"exit_start\":%zu,\"trigger_start\":%zu,\"object_starts\":[%zu,%zu],"
                   "\"end\":%zu,\"ranges\":[", row->exit_start, row->trigger_start,
                   row->object_starts[0], row->object_starts[1], row->end);
            /* Stream the nested offsets after validating every window. */
            int comma = 0;
            om_shot_layout again;
            const char *err = om_walk_shot(p, n, r->prefix_end - 12, row->end,
                                            &again, print_range, &comma);
            if (err) return err;
            printf("]");
        }
        printf("}");
    }
    puts("]");
    return NULL;
}

static const char *scenes(const uint8_t *p, size_t n, const om_index *idx) {
    if (!idx->scene_count) return "no scene data";
    om_scene_layout rows[OM_MAX_SCENES];
    for (size_t i = 0; i < idx->scene_count; ++i) {
        const char *err = om_walk_scene(p, n, idx, i, &rows[i], NULL, NULL);
        if (err) {
            fprintf(stderr, "scene %" PRIu32 ": ", idx->scenes[i].id);
            return err;
        }
    }
    printf("[");
    for (size_t i = 0; i < idx->scene_count; ++i) {
        const om_scene_layout *r = &rows[i];
        printf("%s{\"id\":%" PRIu32 ",\"tag\":%zu,\"entry_list\":%zu,\"entry_ids\":[",
               i ? "," : "", idx->scenes[i].id, idx->scenes[i].offset, r->entry_list);
        for (size_t j = 0; j < r->entry_count; ++j)
            printf("%s%" PRIu32, j ? "," : "", read32(p + r->entry_list + 5 + 21*j));
        printf("],\"shots_end\":%zu,\"initial\":%" PRIu32 ",\"light_list\":%zu,"
               "\"end\":%zu,\"ranges\":[", r->shots_end, r->initial, r->light_list, r->end);
        int comma = 0;
        om_scene_layout again;
        const char *err = om_walk_scene(p, n, idx, i, &again, print_range, &comma);
        if (err) return err;
        printf("]}");
    }
    puts("]");
    return NULL;
}

/* Independently reach the entry list from the scene ID. Use the first shot
   as the upper bound. Do not derive a size from the expected answer. */
static const char *prefixes(const uint8_t *p, size_t n, const om_index *idx) {
    if (!idx->scene_count) return "no scene data";
    om_scene_prefix rows[OM_MAX_SCENES];
    for (size_t i = 0; i < idx->scene_count; ++i) {
        const om_scene *s = &idx->scenes[i];
        size_t first = idx->shots[s->first_shot].offset;
        const char *err = om_walk_scene_prefix(p, n, s->offset + 5, first, &rows[i], NULL, NULL);
        om_scene_layout check = {0};
        if (!err) err = om_walk_scene(p, n, idx, i, &check, NULL, NULL);
        if (!err && rows[i].end != check.entry_list) err = "scene prefix end differs";
        if (err) {
            fprintf(stderr, "scene %" PRIu32 ": ", s->id);
            return err;
        }
    }
    printf("[");
    for (size_t i = 0; i < idx->scene_count; ++i) {
        const om_scene *s = &idx->scenes[i];
        const om_scene_prefix *r = &rows[i];
        printf("%s{\"id\":%" PRIu32 ",\"start\":%zu,\"enter\":%zu,\"leave\":%zu,"
               "\"population\":%zu,\"count\":%zu,\"commands\":%zu,\"end\":%zu,\"ranges\":[",
               i ? "," : "", s->id, s->offset + 5, r->enter, r->leave,
               r->population, r->count, r->commands, r->end);
        int comma = 0;
        om_scene_prefix again;
        const char *err = om_walk_scene_prefix(p, n, s->offset + 5, r->end, &again,
                                               print_range, &comma);
        if (err) return err;
        printf("]}");
    }
    puts("]");
    return NULL;
}

static const char *bitmaps(const uint8_t *p, size_t n) {
    if (n < 6 || n > 2 * OM_MAX_FILE) return "invalid bitmap stream";
    size_t m = read32(p + 2);
    if (m > n) return "truncated first bitmap";
    om_bitmap_result r;
    const char *error = om_compare_bitmaps(p, m, p + m, n - m, &r);
    if (error) return error;
    printf("{\"width\":%zu,\"height\":%zu,\"palette_differences\":%zu,"
           "\"index_differences\":%zu,\"rgb_differences\":%zu,"
           "\"same_rgb_same_index\":%zu,\"same_rgb_new_index\":%zu,"
           "\"new_rgb_same_index\":%zu,\"new_rgb_new_index\":%zu}\n",
           r.width, r.height, r.palette_differences,
           r.counts[0][1] + r.counts[1][1], r.counts[1][0] + r.counts[1][1],
           r.counts[0][0], r.counts[0][1], r.counts[1][0], r.counts[1][1]);
    return NULL;
}

/* A save has its own header and a variable length SoundMgr payload.
   Its nested reports use the forward index. Keep the original default
   index and its search-based comparison limited to compiled files. */
static const char *detail_index(const uint8_t *data, size_t n, om_index *idx) {
    if (n < 128 || data[127]) return om_read_index(data, n, idx);
    om_file_layout r;
    const char *error = om_walk_file(data, n, &r, NULL, NULL);
    if (!error) *idx = r.index;
    return error;
}

int main(int argc, char **argv) {
    int layout = argc >= 2 && !strcmp(argv[1], "--layout");
    if (argc >= 2 && !strcmp(argv[1], "--layers")) layout = 2;
    int scene = argc >= 2 && !strcmp(argv[1], "--scenes");
    int prefix = argc >= 2 && !strcmp(argv[1], "--prefixes");
    int walk = argc >= 2 && !strcmp(argv[1], "--walk");
    int detail = walk || prefix || scene || layout || (argc >= 2 && !strcmp(argv[1], "--details"));
    if (argc > 2 + detail) {
        fprintf(stderr, "Usage: openmib-probe [--details|--layout|--layers|--scenes|--prefixes|--walk] [path] or --bitmaps (binary stdin)\n");
        return 2;
    }
    int compare = argc == 2 && !strcmp(argv[1], "--bitmaps");
    FILE *input = argc == 2 + detail && !compare ? fopen(argv[1 + detail], "rb") : stdin;
    if (!input) { perror("open"); return 2; }
#ifdef _WIN32
    if (input == stdin && _setmode(_fileno(stdin), _O_BINARY) == -1) return 2;
#endif
    size_t capacity = (compare ? 2u : 1u) * OM_MAX_FILE + 1;
    uint8_t *buffer = malloc(capacity);
    if (!buffer) { if (input != stdin) fclose(input); return 2; }
    size_t n = fread(buffer, 1, capacity, input);
    int failed = ferror(input);
    if (input != stdin) fclose(input);
    om_index idx;
    const char *error = failed ? "read failed" :
        compare ? bitmaps(buffer, n) : walk ? walk_file(buffer, n) :
        detail ? detail_index(buffer, n, &idx) : om_read_index(buffer, n, &idx);
    if (!error && prefix) error = prefixes(buffer, n, &idx);
    else if (!error && scene) error = scenes(buffer, n, &idx);
    else if (!error && detail && !walk) error = details(buffer, n, &idx, layout);
    free(buffer);
    if (error) { fprintf(stderr, "%s\n", error); return 1; }
    if (!compare && !detail) {
        print_index(&idx);
        puts("");
    }
    return fflush(stdout) || ferror(stdout) ? 2 : 0;
}
