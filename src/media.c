#include "openmib_media.h"

int om_expand_indexed(uint32_t *rgb, const uint8_t *indexed, size_t pitch,
                      const uint32_t *palette) {
    uint32_t colors[256];
    if (!rgb || !indexed || !palette || pitch < OM_WIDTH || pitch > SIZE_MAX / OM_HEIGHT)
        return 0;
    for (size_t i = 0; i < 256; i++) {
        uint32_t p = palette[i];
        colors[i] = 0xff000000u | (p & 255u) << 16 | (p & 0xff00u) | ((p >> 16) & 255u);
    }
    for (size_t y = 0; y < OM_HEIGHT; y++)
        for (size_t x = 0; x < OM_WIDTH; x++)
            rgb[y * OM_WIDTH + x] = colors[indexed[y * pitch + x]];
    return 1;
}

void om_fingerprint(uint32_t *samples, const uint32_t *rgb) {
    for (size_t y = 10; y < OM_HEIGHT; y += 20)
        for (size_t x = 10; x < OM_WIDTH; x += 20)
            *samples++ = rgb[y * OM_WIDTH + x];
}

unsigned om_match(const uint32_t *samples, const uint32_t *reference) {
    unsigned active = 0, same = 0, transitions = 0;
    uint32_t last = 0;
    for (size_t i = 0; i < OM_SAMPLES; i++) {
        uint32_t p = reference[i];
        if (!(p & 0xfcfcfcu)) continue;
        active++;
        if (samples[i] == p) {
            same++;
            if (last != p) transitions++;
            last = p;
        }
    }
    return active >= 128 && transitions >= 48 ? 1000u * same / active : 0;
}

static unsigned maximum(uint32_t p) {
    unsigned r = (p >> 16) & 255u, g = (p >> 8) & 255u, b = p & 255u;
    unsigned m = r > g ? r : g;
    return m > b ? m : b;
}

/* A bounded, shared RGB gain preserves black, white and saturated highlights. */
static uint32_t lift(uint32_t p) {
    unsigned m = maximum(p);
    unsigned k = 256u + (255u - m) * 256u / (300u + 5u * m);
    uint32_t result = 0xff000000u;
    for (unsigned shift = 0; shift <= 16; shift += 8) {
        unsigned v = (p >> shift) & 255u;
        result |= ((v * k + 128u) >> 8) << shift;
    }
    return result;
}

static unsigned distance(uint32_t a, uint32_t b) {
    unsigned sum = 0;
    for (unsigned shift = 0; shift <= 16; shift += 8) {
        unsigned x = (a >> shift) & 255, y = (b >> shift) & 255;
        sum += x > y ? x - y : y - x;
    }
    return sum;
}

/* Sample a quarter pixel toward each neighbour. Avoid moving high contrast
   edges (in particular small UI strokes) into adjacent pixels. */
static uint32_t quarter(uint32_t a, uint32_t b) {
    if (a == b || distance(a, b) > 86) return a;
    uint32_t rb = ((a & 0xff00ffu) * 3u + (b & 0xff00ffu) + 0x20002u) >> 2;
    uint32_t g = ((a & 0xff00u) * 3u + (b & 0xff00u) + 0x200u) >> 2;
    return 0xff000000u | (rb & 0xff00ffu) | (g & 0xff00u);
}


size_t om_guard_cel(uint32_t *reference, const uint32_t *rgb, const uint32_t *mask,
                    size_t x, size_t y, size_t width, size_t height) {
    if (!reference || !rgb || !mask || x >= OM_WIDTH || y >= OM_HEIGHT ||
        !width || !height || width > OM_WIDTH - x || height > OM_HEIGHT - y) return 0;
    size_t n = 0, matched = 0;
    for (size_t j = 0; j < height; j++)
        for (size_t i = 0; i < width; i++) {
            uint32_t color = mask[j * width + i];
            if (color) {
                n++;
                if (rgb[(y + j) * OM_WIDTH + x + i] == color) matched++;
            }
        }
    if (!n || matched * 100 < n * 98) return 0;
    /* Cleared alpha never matches an expanded palette pixel. */
    for (size_t j = 0; j < height; j++)
        for (size_t i = 0; i < width; i++)
            if (mask[j * width + i]) reference[(y + j) * OM_WIDTH + x + i] = 0;
    return n;
}

static int clear_pixel(const uint32_t *src, const uint32_t *ref,
                       int x, int y) {
    for (int j = (y > 0 ? -1 : 0); j <= (y + 1 < OM_HEIGHT ? 1 : 0); j++)
        for (int i = (x > 0 ? -1 : 0); i <= (x + 1 < OM_WIDTH ? 1 : 0); i++) {
            int p = (y + j) * OM_WIDTH + x + i;
            if (src[p] != ref[p]) return 0;
        }
    return 1;
}

size_t om_present2x(uint32_t *output, const uint32_t *rgb, enum om_filter mode,
                    const uint32_t *original, const uint32_t *replacement) {
    size_t replaced = 0;
    const int stride = 2 * OM_WIDTH;
    for (int y = 0; y < OM_HEIGHT; y++) {
        for (int x = 0; x < OM_WIDTH; x++) {
            int p = y * OM_WIDTH + x, d = 2 * (y * stride + x);
            uint32_t c = rgb[p];
            if (original && replacement && clear_pixel(rgb, original, x, y)) {
                output[d] = replacement[d];
                output[d + 1] = replacement[d + 1];
                output[d + stride] = replacement[d + stride];
                output[d + stride + 1] = replacement[d + stride + 1];
                replaced++;
            } else if (mode != OM_POINT) {
                uint32_t left = quarter(c, x ? rgb[p - 1] : c);
                uint32_t right = quarter(c, x + 1 < OM_WIDTH ? rgb[p + 1] : c);
                uint32_t up = y ? rgb[p - OM_WIDTH] : c;
                uint32_t down = y + 1 < OM_HEIGHT ? rgb[p + OM_WIDTH] : c;
                output[d] = quarter(left, up);
                output[d + 1] = quarter(right, up);
                output[d + stride] = quarter(left, down);
                output[d + stride + 1] = quarter(right, down);
            } else {
                output[d] = output[d + 1] = c;
                output[d + stride] = output[d + stride + 1] = c;
            }
        }
    }
    if (mode == OM_SHADOWS)
        for (size_t i = 0; i < 4 * OM_PIXELS; i++) output[i] = lift(output[i]);
    return replaced;
}

static float absolute(float f) { return f < 0.f ? -f : f; }

void om_limit48(struct om_bus *state, const float *input, int16_t *pcm,
                size_t frames, size_t channels, float master, float *scratch) {
    if ((channels != 1 && channels != 2) || frames > SIZE_MAX / channels) return;
    /* Preview the next millisecond within this block without delaying playback.
       The forward pass limits release to one gain unit per 80 ms. */
    float next = 1.f;
    if (!state->gain) state->gain = state->minimum = 1.f;
    for (size_t k = frames; k > 0; k--) {
        size_t i = k - 1;
        float l = absolute(input[channels * i] * master);
        float r = channels == 2 ? absolute(input[channels * i + 1] * master) : l;
        float peak = l > r ? l : r;
        float cap = peak > 0.94f ? 0.94f / peak : 1.f;
        if (peak > 1.f) state->overs++;
        next += 1.f / 48.f;
        scratch[i] = next = next < cap ? next : cap;
    }
    for (size_t i = 0; i < frames; i++) {
        state->gain += 1.f / 3840.f;
        if (state->gain > scratch[i]) state->gain = scratch[i];
        if (state->gain < state->minimum) state->minimum = state->gain;
        for (size_t ch = 0; ch < channels; ch++) {
            size_t k = channels * i + ch;
            pcm[k] = (int16_t)(input[k] * master * state->gain * 32767.f);
        }
    }
}
