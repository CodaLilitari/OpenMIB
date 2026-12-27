#include "openmib.h"
#include <stdio.h>
#include <string.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "line %d: %s\n", __LINE__, #test); return 1; } } while (0)

typedef struct {
    const char *name;
    size_t a, b;
} part;
static const part wanted[] = {
    {"Command", 53, 138}, {"Script", 13, 138}, {"Script", 138, 178},
    {"Object2D", 186, 203}, {"Object2D", 253, 270}, {"Brain", 248, 282}
};

typedef struct { size_t seen; int failed; } visits;
static void check_range(void *ctx, const char *name, size_t a, size_t b) {
    visits *v = ctx;
    if (v->seen >= sizeof wanted / sizeof *wanted) { v->failed = 1; return; }
    const part *next = &wanted[v->seen++];
    if (strcmp(next->name, name) || a != next->a || b != next->b) {
        fprintf(stderr, "unexpected %s [%zu,%zu) at visit %zu\n", name, a, b, v->seen);
        v->failed = 1;
    }
}

static int check_prefix(void) {
    /* Start one byte in. This synthetic actor has neither inventory nor
       animations and still contains the complete fixed object body. */
    enum { BASE = 29, END = BASE + 4848 };
    uint8_t data[END + 10] = {0};
    data[5] = 3;
    data[24] = 1;
    data[28] = 3;
    data[BASE + 4622] = 0x14;
    om_scene_prefix out;
    unsigned char original[sizeof out];
    memset(&out, 0xa5, sizeof out);
    memcpy(original, &out, sizeof out);
    CHECK(om_walk_scene_prefix(NULL, 1, 0, 1, &out, NULL, NULL));
    CHECK(om_walk_scene_prefix(data, sizeof data, 1, END, NULL, NULL, NULL));
    CHECK(om_walk_scene_prefix(data, sizeof data, SIZE_MAX, END, &out, NULL, NULL));
    CHECK(om_walk_scene_prefix(data, sizeof data, 1, SIZE_MAX, &out, NULL, NULL));
    CHECK(om_walk_scene_prefix(data, SIZE_MAX, 1, END, &out, NULL, NULL));
    for (size_t stop = 0; stop < END; ++stop) {
        CHECK(om_walk_scene_prefix(data, sizeof data, 1, stop, &out, NULL, NULL));
        CHECK(memcmp(original, &out, sizeof out) == 0);
    }
    CHECK(!om_walk_scene_prefix(data, sizeof data, 1, sizeof data, &out, NULL, NULL));
    CHECK(out.count == 1 && out.population == 24 && out.commands == 0 && out.end == END);
    return 0;
}

static int check_file(void) {
    enum { END = 128 + 4848 + 46 };
    uint8_t data[END + 1];
    static const char header[] = "\r\nGigawatt Studios\r\nMen in Black v1.00.37\r\nPlayer File\r\n\r\n\x1a";
    memset(data, 0, sizeof data);
    memset(data, '-', 125);
    memcpy(data, header, sizeof header);
    data[125] = 1;
    data[127] = 37;
    data[128 + 4622] = 0x14;
    om_file_layout out;
    unsigned char original[sizeof out];
    memset(&out, 0xaa, sizeof out);
    memcpy(original, &out, sizeof out);
    CHECK(om_walk_file(NULL, END, &out, NULL, NULL));
    CHECK(om_walk_file(data, END, NULL, NULL, NULL));
    CHECK(om_walk_file(data, SIZE_MAX, &out, NULL, NULL));
    CHECK(om_walk_file(data, END+1, &out, NULL, NULL));
    CHECK(memcmp(original, &out, sizeof out) == 0);
    for (size_t stop = 0; stop < END; ++stop) {
        CHECK(om_walk_file(data, stop, &out, NULL, NULL));
        CHECK(memcmp(original, &out, sizeof out) == 0);
    }
    CHECK(!om_walk_file(data, END, &out, NULL, NULL));
    CHECK(out.end == END && !strcmp(out.index.kind, "Player"));
    return 0;
}

static int check_weapon(void) {
    uint8_t data[55] = {0};
    data[1] = 20;
    data[5] = 99;
    data[11] = 0x80;
    data[12] = 0x3f;
    data[13] = 0x42;
    data[14] = 1;
    data[17] = 2;
    data[19] = 3;
    data[23] = 0xda;
    data[54] = 0x7e;
    om_weapon_settings v;
    unsigned char previous[sizeof v];
    memset(&v, 0x5a, sizeof v);
    memcpy(previous, &v, sizeof v);
    CHECK(om_read_weapon_settings(NULL, sizeof data, 0, &v));
    CHECK(om_read_weapon_settings(data, sizeof data, 0, NULL));
    CHECK(om_read_weapon_settings(data, sizeof data, SIZE_MAX, &v));
    CHECK(om_read_weapon_settings(data, SIZE_MAX, 1, &v));
    for (size_t n = 0; n < sizeof data; ++n) {
        CHECK(om_read_weapon_settings(data, n, 1, &v));
        CHECK(!memcmp(previous, &v, sizeof v));
    }
    CHECK(!om_read_weapon_settings(data, sizeof data, 1, &v));
    CHECK(v.ammo == 20 && v.maximum == 99 && v.kickback_bits == 0x3f800000u);
    CHECK(v.byte_a == 0x42 && v.byte_b == 1 && v.variation == 0x20000u && v.field18 == 3);
    CHECK(v.effect[0] == 0xda && v.effect[31] == 0x7e);
    return 0;
}

static int check_icon(void) {
    uint8_t data[38] = {0};
    om_icon got;
    unsigned char original[sizeof got];
    memset(&got, 0xbc, sizeof got);
    memcpy(original, &got, sizeof got);
    CHECK(om_read_icon(NULL, sizeof data, 1, &got));
    CHECK(om_read_icon(data, sizeof data, 1, NULL));
    CHECK(om_read_icon(data, sizeof data, SIZE_MAX, &got));
    CHECK(om_read_icon(data, SIZE_MAX, 1, &got));
    for (size_t end = 0; end < sizeof data; ++end) {
        CHECK(om_read_icon(data, end, 1, &got));
        CHECK(!memcmp(original, &got, sizeof got));
    }
    memcpy(data + 5, "ABCDEFGHIJKLM", 13);
    data[18] = 8; data[19] = 1; data[22] = 22; data[26] = 1;
    data[33] = 0x80; data[34] = 78;
    CHECK(!om_read_icon(data, sizeof data, 1, &got));
    CHECK(!memcmp(got.name, data + 5, 13));
    CHECK(got.width == 264 && got.height == 22 && got.flag == 1);
    CHECK(got.x == UINT32_C(0x80000000) && got.y == 78);
    return 0;
}

int main(void) {
    CHECK(!check_icon());
    CHECK(!check_weapon());
    CHECK(!check_file());
    CHECK(!check_prefix());
    /* A deliberately unaligned ID, one message and an empty exit. One
       top-level object and another inside the optional trailing brain. */
    uint8_t data[286] = {0};
    data[1] = 0xa1; data[2] = 0x0f;   /* 4001 */
    data[5] = 0x90; data[6] = 0x01;   /* 400 */
    data[9] = 1;
    data[45] = data[49] = data[170] = 1;
    data[53] = 12;
    data[182] = 1;
    data[245] = 0x80; data[246] = 0xbf;
    data[247] = data[252] = 1;
    om_shot_layout out;
    unsigned char snapshot[sizeof out];
    memset(&out, 0xa5, sizeof out);
    memcpy(snapshot, &out, sizeof out);
    CHECK(om_walk_shot(NULL, 1, 0, 1, &out, NULL, NULL));
    CHECK(om_walk_shot(data, sizeof data, 1, 282, NULL, NULL, NULL));
    CHECK(om_walk_shot(data, sizeof data, SIZE_MAX, 282, &out, NULL, NULL));
    CHECK(om_walk_shot(data, sizeof data, 1, SIZE_MAX, &out, NULL, NULL));
    CHECK(om_walk_shot(data, SIZE_MAX, 1, 282, &out, NULL, NULL));
    /* The real buffer is longer than the reader window. Trailing bytes
       must never satisfy a short window or change the result on failure. */
    for (size_t stop = 0; stop < 282; ++stop) {
        CHECK(om_walk_shot(data, sizeof data, 1, stop, &out, NULL, NULL));
        CHECK(memcmp(snapshot, &out, sizeof out) == 0);
    }
    visits v = {0};
    CHECK(!om_walk_shot(data, sizeof data, 1, sizeof data, &out, check_range, &v));
    CHECK(!v.failed && v.seen == sizeof wanted / sizeof *wanted);
    CHECK(out.fields.id == 4001 && out.fields.camera_offset == 207 && out.end == 282);
    return 0;
}
