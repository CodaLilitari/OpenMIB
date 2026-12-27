/* Optional observer for Linux or Windows. Link to the external lifted reference.
   Guest layout applies to the two pinned x86 PC editions. Only an
   explicit OM_INVENTORY build can redirect selected field calls. */
#include <errno.h>
#include <inttypes.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#ifdef OM_FILES
#include <sys/stat.h>
#endif
#include <unistd.h>

extern ptrdiff_t g_mem_base;
extern uint32_t g_ecx, g_esp;

static const uint8_t *guest(uint32_t address) {
    return (const uint8_t *)((uintptr_t)g_mem_base + address);
}

static uint32_t word(uint32_t address) {
    uint32_t value;
    memcpy(&value, guest(address), sizeof value);
    return value;
}

/* Associate a filled guest buffer with its observed file position. A short
   last read can leave the kernel cursor short of the full buffer capacity.
   Use bytes actually returned, and never seek to change the file position. */
struct fill {
    void *base;
    size_t size;
    off_t start;
};
enum { HISTORY = 32 };
static _Thread_local struct fill fills[HISTORY];
static _Thread_local unsigned next_fill;

#ifdef OM_FILES
/* Only for the 15 pinned inventory candidates. A short non-cryptographic
   fingerprint of the first 128 payload bytes separates even the two
   files sharing an internal name. Never print file paths or data. */
static uint64_t fingerprint(const uint8_t *payload, size_t n) {
    uint64_t key = UINT64_C(14695981039346656037);
    for (size_t j = 0; j < n; ++j)
        key = (key ^ payload[j]) * UINT64_C(1099511628211);
    return key;
}
#endif

#if defined(_WIN32)
typedef int read_result;
typedef unsigned int read_length;
#else
typedef ssize_t read_result;
typedef size_t read_length;
#endif
extern read_result __real_read(int, void *, read_length);
read_result __wrap_read(int fd, void *dest, read_length count) {
    read_result n = __real_read(fd, dest, count);
    int saved = errno;
    off_t end = n > 0 ? lseek(fd, 0, SEEK_CUR) : -1;
#if defined(OM_FILES) && !defined(OM_PLAY_READS)
    static const char banner[] = "\r\nGigawatt Studios\r\nMen in Black v1.00.37\r\n";
    if (n >= 128 && end == n && !memcmp(dest, banner, sizeof banner - 1)) {
        /* Art and save files may share the studio banner. Log no paths. */
        static const char *const types[] = {
            "Game Manager", "Level", "Shot", "Player", "Item", "Weapon"
        };
        const char *title = (const char *)dest + sizeof banner - 1;
        for (size_t i = 0; i < sizeof types / sizeof *types; ++i) {
            size_t len = strlen(types[i]);
            if (memcmp(title, types[i], len) || memcmp(title + len, " File\r\n", 7)) continue;
            struct stat st;
            if (fstat(fd, &st)) continue;
            if (!strcmp(types[i], "Weapon") || !strcmp(types[i], "Item")) {
                if (n < 256) {
                    fprintf(stderr, "[openmib-files] short inventory fill\n");
                    continue;
                }
                fprintf(stderr, "[openmib-files] header kind=%s size=%jd key=%016" PRIx64 "\n",
                        types[i], (intmax_t)st.st_size, fingerprint((const uint8_t *)dest + 128, 128));
            } else {
                fprintf(stderr, "[openmib-files] header kind=%s size=%jd\n",
                        i ? types[i] : "Manager", (intmax_t)st.st_size);
            }
        }
    }
#endif
    fills[next_fill++ % HISTORY] = (struct fill){
        dest, n > 0 ? (size_t)n : 0, n > 0 && end >= n ? end - n : -1
    };
    errno = saved;
    return n;
}

static const struct fill *recent_fill(uint32_t base) {
    for (unsigned i = 0; i < HISTORY; ++i) {
        const struct fill *f = &fills[(next_fill - 1 - i) % HISTORY];
        if (f->base == guest(base)) return f->start >= 0 ? f : NULL;
    }
    return NULL;
}

/* BinStream+0x12c points to the start/cursor pair. Report the ID position
   at Numbered_Read entry. Level tags precede it, standalone IDs have no tag. */
static int64_t id_offset(uint32_t stream) {
    uint32_t buffer = word(stream + 0x12c);
    uint32_t base = word(buffer), cursor = word(buffer + 4);
    const struct fill *f = recent_fill(base);
    if (!f || cursor < base || cursor - base > f->size || f->start > INT64_MAX - (cursor - base))
        return -1;
    return f->start + (cursor - base);
}

#ifndef OM_PLAY_READS
/* Track only the current reader. A scene contains multiple nested shots. */
typedef struct {
    const char *kind;
    uint32_t object, stream, id, parent, flags, camera[10], tail;
    int64_t start, cursor, prefix_end, camera_start, after_tail;
    unsigned stage;
    int shot;
} observation;
static _Thread_local observation *active;

static void check(int ok, const char *message) {
    if (!ok) fprintf(stderr, "[openmib] invalid %s\n", message);
}
#endif

#ifdef OM_FILES
/* Verify the actual destination of each observed Sprite2D transfer. The
   four leading bytes have no matching call at this site. Keep them out
   of the assignment claim. */
typedef struct {
    uint32_t owner, stream;
    int64_t start;
    unsigned stage;
    int bad;
    uint8_t name[13];
    int split_name;
    uint32_t fields[5];
} icon_observation;
static _Thread_local icon_observation *icon;

extern void __real_sub_00411BA0(void);
#ifdef OM_INVENTORY
extern void om_inventory_field(int settings, unsigned slot, size_t filled,
                               const uint8_t *split_name);
static void read_field(int bad, int settings, unsigned slot) {
    if (bad) { __real_sub_00411BA0(); return; }
    const struct fill *f = recent_fill(word(word(g_ecx + 0x12c)));
    const uint8_t *prior = !settings && slot && icon && icon->split_name ? icon->name : NULL;
    om_inventory_field(settings, slot, f ? f->size : 0, prior);
}
#else
#define read_field(bad, settings, slot) __real_sub_00411BA0()
#endif

static void icon_field(icon_observation *i) {
    uint32_t dest = word(g_esp + 4), bytes = word(g_esp + 8);
    unsigned slot = i->stage;
    uint32_t target = slot ? 44u + 4u*(slot - 1u) : 28u;
    int64_t position = i->start + (slot ? 17 + 4*((int64_t)slot - 1) : 4);
    if (slot >= 6 || i->owner > UINT32_MAX-64 || !i->owner || target + i->owner != dest ||
        bytes != (slot ? 4u : 13u) || i->start < 0 || id_offset(i->stream) != position) i->bad = 1;
    /* A save can put the icon name across a buffer refill. Keep a copy
       of the remaining name bytes before the reference refills in place. */
    size_t prefix = 0;
    if (!i->bad && !slot) {
        uint32_t desc = word(i->stream + 0x12c), cursor = word(desc + 4), limit = word(desc + 8);
        const struct fill *f = recent_fill(word(desc));
        if (f && cursor < limit && limit - cursor < 13 && limit - word(desc) == f->size) {
            prefix = limit - cursor;
            memcpy(i->name, guest(cursor), prefix);
        }
    }
    read_field(i->bad, 0, slot);
    int saved = errno;
    if (id_offset(i->stream) != position + bytes) i->bad = 1;
    if (!i->bad && prefix) {
        uint32_t desc = word(i->stream + 0x12c), base = word(desc);
        const struct fill *f = recent_fill(base);
        size_t suffix = 13 - prefix;
        if (f && f->start == position + (int64_t)prefix && f->size >= suffix &&
            word(desc + 4) - base == suffix && !memcmp(i->name, guest(dest), prefix) &&
            !memcmp(guest(base), guest(dest) + prefix, suffix)) i->split_name = 1;
    }
    if (!i->bad) {
        if (!slot) memcpy(i->name, guest(dest), 13);
        else i->fields[slot-1] = word(dest);
        ++i->stage;
    }
    errno = saved;
}

/* The Weapon reader calls Item twice. Its first Item shares the destination
   and stream with the outer object. Only the next eight reads belong to
   these settings. The sound readers and second Item have their own state. */
typedef struct {
    uint32_t owner, stream, temporary;
    int64_t start, at;
    unsigned stage;
    int bad;
    uint32_t values[7];
    uint8_t effect[32];
} weapon_observation;

static _Thread_local weapon_observation *weapon;

static void weapon_field(weapon_observation *w) {
    static const uint32_t offset[] = {0, 4, 8, 12, 13, 14, 18, 22, 54};
    static const uint32_t target[] = {5000, 5004, 5008, 0, 0, 5020, 5028, 5040};
    unsigned i = w->stage++;
    uint32_t dest = word(g_esp + 4), bytes = word(g_esp + 8);
    int64_t pos = w->at + offset[i];
    if (!dest || id_offset(w->stream) != pos || bytes != offset[i+1] - offset[i] ||
        (target[i] && dest != w->owner + target[i])) w->bad = 1;
    if (i == 3) w->temporary = dest;
    if (i == 4 && w->temporary != dest) w->bad = 1;
    read_field(w->bad, 1, i);
    int saved = errno;
    if (id_offset(w->stream) != pos + bytes) w->bad = 1;
    if (!w->bad) {
        if (i == 7) memcpy(w->effect, guest(dest), sizeof w->effect);
        else w->values[i] = target[i] ? word(dest) : *guest(dest);
    }
    errno = saved;
}

static void observe_weapon(void (*reader)(void), uint32_t stream, int64_t start) {
    weapon_observation w = { .owner = g_ecx, .stream = stream, .start = start, .at = -1 };
    weapon_observation *parent = weapon;
    if (parent || start < 0 || !w.owner || w.owner > UINT32_MAX - 5071) w.bad = 1;
    weapon = &w;
    reader();
    int saved = errno;
    weapon = parent;
    const uint32_t *v = w.values;
    /* Check persistence at return, separately from the immediate writes.
       The two byte transfers reuse a temporary, not direct object writes. */
    if (w.bad || w.stage != 8 || w.at <= start || id_offset(stream) <= w.at + 155 ||
        memcmp(v, guest(w.owner + 5000), 12) || word(w.owner + 5012) != v[3] ||
        word(w.owner + 5016) != v[4] || word(w.owner + 5020) != v[5] ||
        word(w.owner + 5028) != v[6] || memcmp(w.effect, guest(w.owner + 5040), 32)) {
        fprintf(stderr, "[openmib-weapon] invalid field sequence\n");
    } else {
        fprintf(stderr, "[openmib-weapon] start=%" PRId64 " at=%" PRId64
                " ammo=%" PRIu32 " max=%" PRIu32 " kick=%08" PRIx32
                " bytes=%" PRIu32 ",%" PRIu32 " variation=%" PRIu32
                " field=%" PRIu32 " effect=%016" PRIx64 "\n",
                start, w.at, v[0], v[1], v[2], v[3], v[4], v[5], v[6],
                fingerprint(w.effect, sizeof w.effect));
    }
    errno = saved;
}

static void observed_part(const char *kind, void (*reader)(void), uint32_t stream, int64_t start) {
    if (!strcmp(kind, "Weapon")) { observe_weapon(reader, stream, start); return; }
    if (weapon && weapon->at < 0 && !strcmp(kind, "Item") && weapon->owner == g_ecx) {
        if (stream != weapon->stream || start != weapon->start) weapon->bad = 1;
        reader();
        int saved = errno;
        weapon->at = id_offset(stream);
        if (weapon->at < 0 || weapon->at > INT64_MAX - 155) weapon->bad = 1;
        errno = saved;
        return;
    }
    if (strcmp(kind, "Sprite2D")) { reader(); return; }
    icon_observation record = { .owner = g_ecx, .stream = stream, .start = start };
    icon_observation *parent = icon;
    icon = &record;
    reader();
    int saved = errno;
    icon = parent;
    /* The copy was observed. Check that it survived until return too. */
    if (parent || record.bad || record.stage != 6 || id_offset(stream) != start + 37 ||
        memcmp(record.name, guest(record.owner + 28), 13) ||
        memcmp(record.fields, guest(record.owner + 44), 20)) {
        fprintf(stderr, "[openmib-icon] invalid field sequence\n");
    } else {
        const uint32_t *v = record.fields;
        fprintf(stderr, "[openmib-icon] start=%" PRId64 " name=%016" PRIx64
                " w=%" PRIu32 " h=%" PRIu32 " field=%" PRIu32 " x=%" PRIu32 " y=%" PRIu32 "\n",
                start, fingerprint(record.name, 13), v[0], v[1], v[2], v[3], v[4]);
    }
    errno = saved;
}

static int inventory_field(void) {
    if (icon && icon->stream == g_ecx) { icon_field(icon); return 1; }
    if (weapon && !weapon->bad && weapon->at >= 0 && weapon->stage < 8 &&
        weapon->stream == g_ecx) { weapon_field(weapon); return 1; }
    return 0;
}
#endif

#ifdef OM_PLAY_READS
/* No scene, audio or clock instrumentation in ordinary play. Each of
   the three inventory routines supplies its stream as the first argument. */
#define LIVE_PART(f, label)                                            \
    extern void __real_##f(void);                                      \
    void __wrap_##f(void) {                                            \
        uint32_t stream = word(g_esp + 4);                             \
        observed_part(label, __real_##f, stream, id_offset(stream));   \
    }
#define EXPAND_LIVE(f, label) LIVE_PART(f, label)
#define LIVE(kind) EXPAND_LIVE(OM_##kind, #kind)
LIVE(Item)
LIVE(Weapon)
LIVE(Sprite2D)

void __wrap_sub_00411BA0(void) {
    if (!inventory_field()) __real_sub_00411BA0();
}
#else
#ifdef OM_RANGES
/* Observe the cursor on both sides of each reader, including those nested
   inside a brain after the marker. Emit children before their containers. */
enum scope { IN_SHOT, IN_SCENE, IN_PREFIX, SHARED, IN_FILE };
static void range(const char *name, enum scope scope, void (*read_part)(void)) {
    const observation *r = active;
#ifdef OM_FILES
    if (!r) {
        uint32_t stream = word(g_esp + 4);
        int64_t start = id_offset(stream);
        observed_part(name, read_part, stream, start);
        int saved = errno;
        fprintf(stderr, "[openmib-files] kind=%s start=%" PRId64 " end=%" PRId64 "\n",
                name, start, id_offset(stream));
        errno = saved;
        return;
    }
    if (scope == IN_FILE) { read_part(); return; }
#endif
    if (scope == SHARED) scope = r && !r->shot ? IN_PREFIX : IN_SHOT;
    int shot = scope == IN_SHOT;
    if (!r || r->shot != shot || (shot ? (r->stage < 3 || r->stage > 14) : r->stage != 1)) {
        read_part();
        return;
    }
    int64_t start = id_offset(r->stream);
#ifdef OM_FILES
    observed_part(name, read_part, r->stream, start);
#else
    read_part();
#endif
    int saved = errno;
    int64_t end = id_offset(r->stream);
    fprintf(stderr, "[openmib] %srange id=%" PRIu32 " kind=%s start=%" PRId64 " end=%" PRId64 "\n",
            shot ? "" : scope == IN_PREFIX ? "prefix-" : "scene-", r->id, name, start, end);
    errno = saved;
}

#define WRAP_PART(function, name, scene)                                 \
    extern void __real_##function(void);                                 \
    void __wrap_##function(void) { range(name, scene, __real_##function); }
#define EXPAND_PART(function, name, scene) WRAP_PART(function, name, scene)
#ifdef OM_FILES
#define FILE_PART(name) EXPAND_PART(OM_##name, #name, IN_FILE)
FILE_PART(Game)
FILE_PART(PlayerMovie)
FILE_PART(Frame2D)
FILE_PART(Player)
FILE_PART(Palette)
FILE_PART(Movie)
FILE_PART(SoundMgr)
FILE_PART(Level)
FILE_PART(Variable)
FILE_PART(Font)
#endif
#define PART(name) EXPAND_PART(OM_##name, #name, IN_SHOT)
#define SCENE_PART(name) EXPAND_PART(OM_##name, #name, IN_SCENE)
#ifdef OM_PREFIXES
#define PREFIX_PART(name) EXPAND_PART(OM_##name, #name, IN_PREFIX)
PREFIX_PART(Anim)
PREFIX_PART(Model)
PREFIX_PART(Sound)
PREFIX_PART(Health)
PREFIX_PART(Ammo)
PREFIX_PART(Weapon)
PREFIX_PART(Item)
PREFIX_PART(Element)
PREFIX_PART(Actor)
PREFIX_PART(ScrptObj)
PREFIX_PART(Object)
PREFIX_PART(Platform)
PREFIX_PART(Creature)
PREFIX_PART(Sprite2D)
EXPAND_PART(OM_Script, "Script", SHARED)
EXPAND_PART(OM_SoundStatic, "SoundStatic", SHARED)
#else
PART(Script)
PART(SoundStatic)
#endif
PART(Trigger)
PART(Object2D)
PART(Cel2D)
PART(Anim2D)
PART(Brain)
PART(Control)
PART(TextBox)
SCENE_PART(SceneTransform)
SCENE_PART(Light)
SCENE_PART(LightCon)
#endif

/* Report the assigned value before any nested shot enters. */
extern void __real_sub_004114E0(void);
void __wrap_sub_004114E0(void) {
    observation *r = active;
    if (!r || r->stage || r->object != g_ecx) {
        __real_sub_004114E0();
        return;
    }
    r->stream = word(g_esp + 4);
    r->start = id_offset(r->stream);
    __real_sub_004114E0();
    int saved = errno;
    r->cursor = id_offset(r->stream);
    check(r->start >= 0 && r->cursor == r->start + 4, "ID cursor");
    r->id = word(r->object + 0x10);
    r->stage = 1;
    fprintf(stderr, "[openmib] %s id=%" PRIu32 " offset=%" PRId64 "\n",
            r->kind, r->id, r->start);
    errno = saved;
}

/* Record actual destinations and cursor motion. Other reads process variable
   length lists between the prefix and the camera. Do not infer their sizes. */
extern void __real_sub_00411BA0(void);
void __wrap_sub_00411BA0(void) {
#ifdef OM_FILES
    if (inventory_field()) return;
#endif
    observation *r = active;
    if (!r || !r->shot || !r->stage || r->stage > 13 || r->stream != g_ecx) {
        __real_sub_00411BA0();
        return;
    }
    uint32_t dest = word(g_esp + 4), bytes = word(g_esp + 8);
    unsigned s = r->stage;
    uint32_t offset = s == 1 ? 0x1cu : s == 2 ? 0x18u : 0x10cu + (s - 3u) * 4u;
    if (s != 13 && dest != r->object + offset) {
        __real_sub_00411BA0();
        return;
    }
    int64_t before = id_offset(r->stream);
    __real_sub_00411BA0();
    int saved = errno;
    int64_t end = id_offset(r->stream);
    check(bytes == (s == 13 ? 1u : 4u) && before >= 0 && end == before + bytes,
          "field width or cursor");
    check(s == 3 ? before >= r->cursor : before == r->cursor, "field order");
    if (s == 1) r->parent = word(dest);
    else if (s == 2) {
        r->flags = word(dest);
        r->prefix_end = end;
    }
    else if (s == 13) {
        r->tail = *guest(dest);
        r->after_tail = end;
    } else {
        if (s == 3) r->camera_start = before;
        r->camera[s - 3] = word(dest);
    }
    r->cursor = end;
    r->stage++;
    errno = saved;
}

static void observe(const char *kind, void (*reader)(void)) {
    observation *outer = active;
    observation r = {.kind = kind, .object = g_ecx, .shot = !strcmp(kind, "shot")};
    active = &r;
    reader();
    int saved = errno;
    active = outer;
    check(r.stage == (r.shot ? 14u : 1u), kind);
#ifdef OM_RANGES
    if (!r.shot && r.stage == 1)
        fprintf(stderr, "[openmib] scene-end id=%" PRIu32 " end=%" PRId64 "\n",
                r.id, id_offset(r.stream));
#endif
    if (r.shot && r.stage == 14) {
        fprintf(stderr, "[openmib] body id=%" PRIu32 " parent=%" PRIu32
                " flags=%" PRIu32 " prefix_end=%" PRId64 " camera=%" PRId64 " words=",
                r.id, r.parent, r.flags, r.prefix_end, r.camera_start);
        for (unsigned i = 0; i < 10; ++i) fprintf(stderr, "%08" PRIx32, r.camera[i]);
        fprintf(stderr, " tail=%" PRIu32 " after=%" PRId64 " end=%" PRId64 "\n",
                r.tail, r.after_tail, id_offset(r.stream));
    }
    errno = saved;
}

#define OBSERVE(function, name)                                        \
    extern void __real_##function(void);                               \
    void __wrap_##function(void) { observe(name, __real_##function); }

#ifdef OM_EN
OBSERVE(sub_00442CA0, "scene")
#elif defined(OM_IT)
OBSERVE(sub_00442D80, "scene")
#else
#error Select OM_EN or OM_IT using the verified build
#endif
OBSERVE(sub_00405D60, "shot")
#endif /* OM_PLAY_READS */
