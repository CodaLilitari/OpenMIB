/* Native comparison of two Windows 8-bit BI_RGB images. This intentionally
   narrow reader accepts the full 256-entry palette used by both teasers. */
#include "openmib.h"
#include "le.h"
#include <string.h>

enum { PALETTE = 54, PIXELS = PALETTE + 4 * 256 };

typedef struct {
    const uint8_t *colors, *pixels;
    size_t width, height, stride;
    int top_down;
} bitmap;

static int parse(bitmap *out, const uint8_t *p, size_t n) {
    if (!p || n < PIXELS || n > OM_MAX_FILE || memcmp(p, "BM", 2) ||
        read32(p + 2) != n || read32(p + 10) != PIXELS || read32(p + 14) != 40 ||
        read32(p + 26) != 0x00080001u || read32(p + 30) ||
        (read32(p + 46) && read32(p + 46) != 256)) return 0;
    uint32_t width = read32(p + 18), height = read32(p + 22);
    int top_down = height > INT32_MAX;
    if (top_down) height = 0u - height;
    if (!width || width > OM_MAX_FILE || !height || height > OM_MAX_FILE) return 0;
    size_t stride = ((size_t)width + 3) & ~(size_t)3;
    if ((n - PIXELS) % stride || (n - PIXELS) / stride != height ||
        (read32(p + 34) && read32(p + 34) != n - PIXELS)) return 0;
    *out = (bitmap){p + PALETTE, p + PIXELS, width, height, stride, top_down};
    return 1;
}

static const uint8_t *row(const bitmap *b, size_t y) {
    return b->pixels + (b->top_down ? y : b->height - 1 - y) * b->stride;
}

const char *om_compare_bitmaps(const uint8_t *left, size_t left_n,
                               const uint8_t *right, size_t right_n,
                               om_bitmap_result *result) {
    bitmap a, b;
    if (!result || !parse(&a, left, left_n) || !parse(&b, right, right_n))
        return "expected two complete 8-bit BI_RGB bitmaps with 256 colors";
    if (a.width != b.width || a.height != b.height) return "different bitmap dimensions";
    om_bitmap_result r = {0};
    r.width = a.width;
    r.height = a.height;
    for (size_t i = 0; i < 256; ++i)
        if (memcmp(a.colors + i * 4, b.colors + i * 4, 3)) ++r.palette_differences;
    for (size_t y = 0; y < a.height; ++y) {
        const uint8_t *l = row(&a, y), *t = row(&b, y);
        for (size_t x = 0; x < a.width; ++x) {
            unsigned index_changed = l[x] != t[x];
            unsigned rgb_changed = memcmp(a.colors + 4 * l[x], b.colors + 4 * t[x], 3) != 0;
            ++r.counts[rgb_changed][index_changed];
        }
    }
    *result = r;
    return NULL;
}
