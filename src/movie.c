#include "openmib_media.h"

/* Catmull-Rom at subpixel centers 1/8, 3/8, 5/8, 7/8. Coefficients
   sum to 1024. Clamp each pass to the two central samples so neither
   side of a high-contrast edge grows a bright or dark outline. */
static const int weights[4][4] = {
    {-49, 987, 93, -7}, {-75, 745, 399, -45},
    {-45, 399, 745, -75}, {-7, 93, 987, -49}
};

static uint32_t cubic(uint32_t a, uint32_t b, uint32_t c, uint32_t d, const int *w) {
    if (b == c) return b;
    uint32_t color = 0xff000000u;
    for (unsigned shift = 0; shift < 24; shift += 8) {
        int l = (int)((b >> shift) & 255u), r = (int)((c >> shift) & 255u);
        int v = w[0] * (int)((a >> shift) & 255u) + w[1] * l + w[2] * r +
                w[3] * (int)((d >> shift) & 255u);
        v = (v + 512) / 1024;
        int low = l < r ? l : r, high = l > r ? l : r;
        color |= (uint32_t)(v < low ? low : v > high ? high : v) << shift;
    }
    return color;
}

void om_movie4x(uint32_t *out, const uint32_t *src, uint32_t *scratch) {
    const int w = OM_MOVIE_WIDTH, h = OM_MOVIE_HEIGHT, stride = 4 * w;
    for (int y = 0; y < h; y++) {
        const uint32_t *row = src + y * w;
        uint32_t *line = scratch + y * stride;
        line[0] = line[1] = row[0];
        for (int x = 0; x + 1 < w; x++) {
            uint32_t a = row[x ? x - 1 : x], d = row[x + 2 < w ? x + 2 : x + 1];
            for (int k = 0; k < 4; k++)
                line[4 * x + 2 + k] = cubic(a, row[x], row[x + 1], d, weights[k]);
        }
        line[stride - 2] = line[stride - 1] = row[w - 1];
    }
    for (int x = 0; x < stride; x++) {
        out[x] = out[stride + x] = scratch[x];
        out[(4 * h - 1) * stride + x] = out[(4 * h - 2) * stride + x] =
            scratch[(h - 1) * stride + x];
    }
    for (int y = 0; y + 1 < h; y++) {
        const uint32_t *b = scratch + y * stride, *c = b + stride;
        const uint32_t *a = y ? b - stride : b, *d = y + 2 < h ? c + stride : c;
        for (int k = 0; k < 4; k++) {
            uint32_t *line = out + (4 * y + 2 + k) * stride;
            for (int x = 0; x < stride; x++)
                line[x] = cubic(a[x], b[x], c[x], d[x], weights[k]);
        }
    }
}
