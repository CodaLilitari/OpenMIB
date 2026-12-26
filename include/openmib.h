#ifndef OPENMIB_H
#define OPENMIB_H
#include <stddef.h>
#include <stdint.h>

/* Bounds for indexing the two verified PC releases. */
enum { OM_MAX_SCENES = 128, OM_MAX_SHOTS = 512, OM_MAX_FILE = 16 * 1024 * 1024 };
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
