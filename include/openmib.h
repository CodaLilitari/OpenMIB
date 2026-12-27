#ifndef OPENMIB_H
#define OPENMIB_H
#include <stddef.h>
#include <stdint.h>

/* Bounds for indexing the two verified PC releases. */
enum { OM_MAX_SCENES = 128, OM_MAX_SHOTS = 512, OM_MAX_FILE = 16 * 1024 * 1024 };
typedef struct {
    const uint8_t *data;
    size_t length, position;
} om_stream;

/* On success copy exactly count bytes, advance position and return 1.
   Return 0 without partial writes on bad arguments or insufficient input.
   The destination has room for count bytes and does not alias the descriptor. */
int om_read_bytes(om_stream *stream, void *dest, size_t count);

typedef struct {
    uint32_t id;
    size_t offset, first_shot, shot_count;
} om_scene;
typedef struct {
    uint32_t id;
    size_t offset;
} om_shot;
typedef struct {
    const char *kind;
    uint8_t version_patch; /* 1.00.xx data revision, independent of the executable */
    char level[9];
    uint32_t start_shot;
    om_shot standalone; /* Shot files only. Offset points to the untagged ID. */
    size_t scene_count, shot_count;
    om_scene scenes[OM_MAX_SCENES];
    om_shot shots[OM_MAX_SHOTS];
} om_index;

/* Return NULL on success, else a static error message. Only use out on success.
   Only Level and Shot payloads are inspected. No file I/O. */
const char *om_read_index(const uint8_t *data, size_t length, om_index *out);

/* Positions of count words and tags before the first scene. Offsets refer
   to the input buffer, never to allocated or serialized C structures. */
typedef struct {
    size_t player, globals, global_scripts, movies, palette;
    size_t variables, scripts, sounds, loading, intro, outro, third, scenes;
} om_level_tables;

typedef struct {
    om_index index;
    om_level_tables tables; /* Level and Save Game */
    size_t second_image, second_image_end; /* Game Manager only, includes tag */
    size_t end;
} om_file_layout;

enum { OM_FIRST_PERSON = 4, OM_NO_BACKPLANE = 2, OM_CAMERA_WORDS = 10 };
typedef struct {
    uint32_t id, parent, flags;
    size_t prefix_end, camera_offset, after;
    uint32_t words[OM_CAMERA_WORDS]; /* Raw binary32 bits, in file order */
    uint8_t tail;
} om_shot_detail;

/* Window begins at the untagged ID, ends just before the next indexed
   record (or EOF). A successful match is unique within this window.
   Does not claim to parse intervening lists or data following the marker. */
const char *om_read_shot(const uint8_t *data, size_t length, size_t id_offset,
                         size_t limit, om_shot_detail *out);

typedef struct {
    om_shot_detail fields;
    size_t exit_start, trigger_start, object_starts[2], end;
} om_shot_layout;

/* Visit complete nested records in reader return order, offsets [start,end).
   No string contents or code are evaluated. A visitor is optional. Discard
   its observations if the walk fails. Output is assigned only on success. */
typedef void (*om_visit_range)(void *context, const char *kind, size_t start, size_t end);

/* Sequentially frame a compiled file or an observed 1.00 test save.
   Saved games use the current level and shot. Unlike om_read_index, this never
   searches for a tag, ID or camera. A non-NULL error leaves out untouched.
   The optional visitor covers records outside the scene and shot walks.
   Fixed-width opaque payloads are skipped, not semantically validated. */
const char *om_walk_file(const uint8_t *data, size_t length, om_file_layout *out,
                         om_visit_range visit, void *context);

/* Fixed-width Sprite2D body at a previously measured range. The first
   four bytes are opaque. The 13-byte name is a field, not a C string.
   Positions and flag are the raw little-endian words. */
typedef struct {
    uint8_t name[13];
    uint32_t width, height, flag, x, y;
} om_icon;

const char *om_read_icon(const uint8_t *data, size_t length, size_t offset, om_icon *out);

/* Exactly 54 serialized bytes after the first Item of a measured Weapon.
   Numeric fields preserve the bit patterns of the original little-endian
   words. No alignment, enum, signedness or string termination is assumed.
   Callers use the individual fields, never sizeof(om_weapon_settings) on disk. */
typedef struct {
    uint32_t ammo, maximum, kickback_bits;
    uint8_t byte_a, byte_b;
    uint32_t variation, field18;
    uint8_t effect[32];
} om_weapon_settings;

const char *om_read_weapon_settings(const uint8_t *data, size_t length, size_t offset,
                                    om_weapon_settings *out);
/* Write one settings block. A bad range leaves the whole destination untouched. */
const char *om_write_weapon_settings(uint8_t *data, size_t length, size_t offset,
                                     const om_weapon_settings *in);

/* The actor sees the maximum instead of the stored count for an unlimited
   weapon. No weapon reads as zero but takes a separate unarmed branch. */
uint32_t om_weapon_available(const om_weapon_settings *weapon);
int om_empty_trigger(const om_weapon_settings *weapon, uint32_t actor_flags);

/* One weapon activation after the actor has decided to fire. Returns nonzero
   when accepted. The caller owns timing, clearing byte_b, and visual effects. */
int om_weapon_use(om_weapon_settings *weapon);

/* Cel2D body and the fixed fields of a Frame2D. The 13-byte field may
   lack a terminator. Positions, selectors and flags are raw unsigned words.
   Supply a range from the walker, which handles variable frame scripts. */
typedef struct {
    uint8_t name[13];
    uint32_t id, width, height, flag;
} om_cel;
typedef struct {
    uint32_t id, x, y, selector;
} om_frame;

const char *om_read_cel(const uint8_t *data, size_t length, size_t offset, om_cel *out);
const char *om_read_frame(const uint8_t *data, size_t length, size_t offset, om_frame *out);

const char *om_walk_shot(const uint8_t *data, size_t length, size_t id_offset,
                         size_t limit, om_shot_layout *out, om_visit_range visit, void *context);

typedef struct {
    size_t enter, leave;          /* Offsets of two optional script tags */
    size_t population, count;     /* Count word and number of outer objects */
    size_t commands, end;         /* Includes abort clauses. End precedes entry list. */
} om_scene_prefix;

/* Begin just after the scene ID. Advance by the serialized counts alone.
   Caller checks end against the separate entry-list measurement. As with
   om_walk_shot, discard any visitor output if this walk fails. */
const char *om_walk_scene_prefix(const uint8_t *data, size_t length, size_t start,
                                 size_t limit, om_scene_prefix *out,
                                 om_visit_range visit, void *context);

typedef struct {
    size_t entry_list, entry_count, shots_end, light_list, light_count, end;
    uint32_t initial; /* Starting shot on its parent scene, zero elsewhere */
} om_scene_layout;

/* Use the level index from these bytes. Check the counted series immediately
   before and after the shots, including each shot boundary. For the preceding
   payload use om_walk_scene_prefix. The same visitor and output rules as om_walk_shot apply. */
const char *om_walk_scene(const uint8_t *data, size_t length, const om_index *index,
                          size_t ordinal, om_scene_layout *out, om_visit_range visit, void *context);

typedef struct {
    size_t width, height, palette_differences;
    size_t counts[2][2]; /* [RGB differs][index differs], excluding padding */
} om_bitmap_result;

/* Zero-copy comparison of 8-bit Windows BMPs, normalized for row order.
   NULL on success. On error the output is untouched. */
const char *om_compare_bitmaps(const uint8_t *left, size_t left_n,
                               const uint8_t *right, size_t right_n,
                               om_bitmap_result *result);
#endif
