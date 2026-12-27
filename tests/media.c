#include "openmib_media.h"
#include "openmib.h"

#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); return 1; } } while (0)

static uint32_t original[OM_PIXELS], current[OM_PIXELS];
static uint32_t art[4 * OM_PIXELS], display[4 * OM_PIXELS];
static uint8_t indices[(OM_WIDTH + 7) * OM_HEIGHT];

static int picture(void) {
    uint32_t palette[256], a[OM_SAMPLES], b[OM_SAMPLES];
    for (int i = 0; i < 256; i++) palette[i] = (uint32_t)i * 0x010101u;
    palette[3] = 0x00302510u;
    for (int y = 0; y < OM_HEIGHT; y++)
        for (int x = 0; x < OM_WIDTH; x++)
            indices[y * (OM_WIDTH + 7) + x] = (uint8_t)((x + y) & 255);
    CHECK(!om_expand_indexed(original, indices, 639, palette));
    CHECK(!om_expand_indexed(original, indices, SIZE_MAX, palette));
    CHECK(om_expand_indexed(original, indices, OM_WIDTH + 7, palette));
    CHECK(original[3] == 0xff102530u && original[3 * OM_WIDTH] == original[3]);
    CHECK(om_present2x(display, original, OM_POINT, NULL, NULL) == 0);
    CHECK(display[6] == original[3] && display[7 + 2 * OM_WIDTH] == original[3]);
    om_fingerprint(a, original);
    CHECK(om_match(a, a) == 1000);
    memset(b, 0, sizeof b);
    CHECK(!om_match(a, b));
    memset(b, 0x11, sizeof b);
    CHECK(!om_match(b, b));
    memcpy(current, original, sizeof current);
    current[10 * OM_WIDTH + 10] = 0xffff00ffu;
    om_fingerprint(b, current);
    CHECK(om_match(b, a) < 1000 && om_match(b, a) > 990);
    for (size_t i = 0; i < 4 * OM_PIXELS; i++) art[i] = 0xff000000u | (uint32_t)i;
    CHECK(om_present2x(display, current, OM_POINT, original, art) == OM_PIXELS - 9u);
    CHECK(display[0] == art[0] && display[1] == art[1]);
    CHECK(display[20 * 2 * OM_WIDTH + 20] == 0xffff00ffu);
    CHECK(display[18 * 2 * OM_WIDTH + 18] == current[9 * OM_WIDTH + 9]);
    CHECK(display[4 * OM_PIXELS - 1] == art[4 * OM_PIXELS - 1]);
    current[0] ^= 1u;
    CHECK(om_present2x(display, current, OM_POINT, original, art) == OM_PIXELS - 13u);
    for (size_t i = 0; i < OM_PIXELS; i++)
        current[i] = i % OM_WIDTH < 8 ? 0xff000000u : 0xffffffffu;
    CHECK(om_present2x(display, current, OM_DETAIL, NULL, NULL) == 0);
    CHECK(display[15] == 0xff000000u && display[16] == 0xffffffffu);
    current[5] = 0xff101010u;
    om_present2x(display, current, OM_DETAIL, NULL, NULL);
    CHECK(display[10] > 0xff000000u && display[10] < current[5]);
    uint32_t previous = display[10];
    om_present2x(display, current, OM_SHADOWS, NULL, NULL);
    CHECK(display[10] > previous && display[0] == 0xff000000u && display[16] == 0xffffffffu);
    return 0;
}


static int foreground(void) {
    uint32_t mask[101] = {0};
    for (size_t i = 0; i < OM_PIXELS; i++) current[i] = original[i] = 0xff101010u;
    CHECK(!om_guard_cel(original, current, mask, 539, 479, 101, 1));
    for (int i = 0; i < 100; i++) mask[i] = 0xff101010u;
    CHECK(!om_guard_cel(original, current, mask, SIZE_MAX, 0, 1, 1));
    CHECK(!om_guard_cel(original, current, mask, 539, 479, SIZE_MAX, 1));
    CHECK(!om_guard_cel(original, current, mask, 539, 479, 101, 2));
    CHECK(!om_guard_cel(original, current, mask, 540, 479, 101, 1));
    size_t start = OM_PIXELS - 101;
    current[start] = current[start + 1] = current[start + 2] = 0xff222222u;
    CHECK(!om_guard_cel(original, current, mask, 539, 479, 101, 1));
    CHECK(original[start] == mask[0]);
    current[start] = mask[0];  /* Exactly 98 percent of the opaque mask matches. */
    CHECK(om_guard_cel(original, current, mask, 539, 479, 101, 1) == 100);
    CHECK(!original[start] && !original[start + 99] && original[start + 100] == mask[0]);
    CHECK(om_present2x(display, current, OM_POINT, original, art) == OM_PIXELS - 204);
    CHECK(display[4 * OM_PIXELS - 1] == mask[0]);  /* 1 px margin */
    return 0;
}

static int movie(void) {
    /* Source 320x240, work 1280x240, 4x output. A black/white step
       must stay flat away from the interpolated four-pixel transition. */
    for (int y = 0; y < OM_MOVIE_HEIGHT; y++)
        for (int x = 0; x < OM_MOVIE_WIDTH; x++)
            original[y * OM_MOVIE_WIDTH + x] = x < 160 ? 0xff202020u : 0xffd0d0d0u;
    om_movie4x(display, original, current);
    for (size_t i = 0; i < 4 * OM_PIXELS; i++) {
        unsigned x = (unsigned)(i % 1280);
        CHECK(display[i] >= 0xff202020u && display[i] <= 0xffd0d0d0u);
        if (x < 638) CHECK(display[i] == 0xff202020u);
        if (x > 641) CHECK(display[i] == 0xffd0d0d0u);
        if (x) CHECK(display[i] >= display[i - 1]);
    }
    CHECK(display[639] < display[640] && display[638] > display[637]);
    return 0;
}

static int layers(void) {
    uint8_t data[41] = {0};
    om_cel cel;
    om_frame frame;
    data[1] = 7;
    memset(data + 5, 'X', 13);
    data[18] = 130;
    data[19] = 1;
    data[22] = 166;
    data[23] = 1;
    CHECK(!om_read_cel(data, 30, 1, &cel));
    CHECK(cel.id == 7 && cel.name[12] == 'X' && cel.width == 386 && cel.height == 422);
    CHECK(om_read_cel(data, 29, 1, &cel) && cel.id == 7);
    CHECK(om_read_cel(data, 30, SIZE_MAX, &cel));
    memset(data, 0, sizeof data);
    data[9] = 254;
    data[13] = 58;
    memset(data + 21, 255, 4);
    CHECK(!om_read_frame(data, 41, 1, &frame));
    CHECK(frame.x == 254 && frame.y == 58 && frame.selector == UINT32_MAX);
    CHECK(om_read_frame(data, 40, 1, &frame) && frame.x == 254);
    CHECK(om_read_frame(data, 41, SIZE_MAX, &frame));
    return 0;
}

static int stereo(void) {
    struct om_bus bus = {0};
    float in[256], scratch[128];
    int16_t out[256];
    for (size_t i = 0; i < 128; i++) {
        in[2 * i] = 0.25f;
        in[2 * i + 1] = -0.125f;
    }
    om_limit48(&bus, in, out, 128, 2, 1.f, scratch);
    CHECK(bus.gain == 1.f && !bus.overs && out[0] == 8191 && out[1] == -4095);
    in[200] = 2.f;
    in[201] = -1.f;
    om_limit48(&bus, in, out, 128, 2, 1.f, scratch);
    CHECK(bus.overs == 1 && bus.minimum > 0.46f && bus.minimum < 0.48f);
    CHECK(out[0] == 8191 && out[198] < 4200);
    CHECK(out[200] > 30790 && out[200] < 30810);
    CHECK(out[200] + 2 * out[201] <= 1 && out[200] + 2 * out[201] >= -1);
    float last = bus.gain;
    om_limit48(&bus, in, out, 64, 2, 1.f, scratch);
    CHECK(out[0] < 4200 && bus.gain > last);
    for (int i = 0; i < 64; i++) om_limit48(&bus, in, out, 64, 2, 1.f, scratch);
    CHECK(bus.gain == 1.f && out[0] == 8191);
    om_limit48(&bus, in, out, 128, 2, 0.f, scratch);
    CHECK(out[200] == 0 && out[201] == 0);
    return 0;
}

static int mono(void) {
    struct om_bus bus = {0};
    float in[] = {-1.5f, -0.5f, 0.f, 1.5f}, scratch[4];
    int16_t out[5] = {0, 0, 0, 0, 123};
    om_limit48(&bus, in, out, 4, 3, 1.f, scratch);
    CHECK(!bus.gain && !out[0]);
    om_limit48(&bus, in, out, 4, 1, 1.f, scratch);
    CHECK(bus.overs == 2 && out[4] == 123 && !out[2]);
    CHECK(out[0] == -out[3] && out[0] < -30790 && out[0] > -30810);
    CHECK(out[1] < -10260 && out[1] > -10300);
    return 0;
}

int main(void) {
    return picture() || foreground() || movie() || stereo() || mono() || layers();
}
