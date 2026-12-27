/* Linux-only, synthetic fixture for the optional media adapter.
   Exercise the actual C loader without a game build or retail files. */
#include "../tools/media_host.c"

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); return 1; } } while (0)

int __real_main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    return 0;
}

int __real_hle_host_path(const char *guest, char *out, size_t cap) {
    if (cap < 5 || !guest) return 0;
    memcpy(out, "base", 5);
    errno = EDOM;
    return 1;
}

static uint8_t source[OM_PIXELS];
static uint32_t palette[256], picture[5 * OM_PIXELS + 5];
static const uint32_t paint = 0xff00cafeu;

static int make_pair(char *name, int append_byte) {
    struct scene_header header = {"OMPAIR1", sizeof picture, {0}};
    om_fingerprint(header.samples, picture);
    uLongf used = compressBound(header.bytes);
    unsigned char *data = malloc(used);
    CHECK(data != NULL);
    CHECK(compress2(data, &used, (const Bytef *)picture, header.bytes, Z_BEST_SPEED) == Z_OK);
    FILE *file = fopen(name, "wb");
    CHECK(file);
    CHECK(fwrite(&header, sizeof header, 1, file) == 1);
    CHECK(fwrite(data, 1, used, file) == used);
    if (append_byte) CHECK(fputc(0, file) == 0);
    free(data);
    CHECK(!fclose(file));
    return 0;
}

int main(void) {
    unsetenv("OPENMIB_MEDIA");
    char out[120], name[] = "/tmp/om-scene-XXXXXX";
    int fd = mkstemp(name);
    CHECK(fd >= 0 && !close(fd));
    for (size_t i = 0; i < OM_PIXELS; ++i) source[i] = 1 + (i % OM_WIDTH) / 20 % 2;
    palette[1] = 0x204060;
    palette[2] = 0x6080a0;
    CHECK(om_expand_indexed(picture, source, OM_WIDTH, palette));
    for (int i = OM_PIXELS; i < 5 * OM_PIXELS; ++i) picture[i] = paint;
    /* Protect one visible foreground pixel and its neighbors. */
    uint32_t *mask = picture + 5 * OM_PIXELS;
    mask[0] = mask[1] = 8;
    mask[2] = mask[3] = 1;
    mask[4] = picture[0];
    CHECK(!make_pair(name, 0));
    FILE *plan = tmpfile();
    CHECK(plan);
    fprintf(plan, "OpenMIB 1 it 1 0 1\npage\tart/3d/textures/test.bmp\t/page.bmp\n"
                  "audio\taudio/test.wav\t/test.wav\nscene\tart/example/test.bmp\t%s\n", name);
    rewind(plan);
    CHECK(read_plan(plan));
    CHECK(!fclose(plan));
    CHECK(om_device_rate == 48000 && om_movie_hd && !filter && nfiles == 2 && nscenes == 1);
    CHECK(__wrap_hle_host_path("c:\\AUDIO\\test.WAV", out, sizeof out) == 1);
    CHECK(!strcmp(out, "/test.wav") && errno == EDOM);
    CHECK(__wrap_hle_host_path("C:/Art/3D/TexTures/Test.bmp", out, sizeof out) == 1);
    CHECK(!strcmp(out, "/page.bmp") && audio_hits == 1 && page_hits == 1);
    CHECK(__wrap_hle_host_path("D:/Audio/test.wav", out, sizeof out) && !strcmp(out, "base"));
    CHECK(__wrap_hle_host_path("C:/Audio/test.wav", out, 5) && !strcmp(out, "base"));
    CHECK(__wrap_hle_host_path("C:/Audio/absent.wav", out, sizeof out) && !strcmp(out, "base"));

    const uint8_t *px = source;
    int w = OM_WIDTH, h = OM_HEIGHT, pitch = w, bpp = 8;
    CHECK(!cache[0].pixels);
    om_capture(&px, &w, &h, &pitch, &bpp, palette);
    CHECK(px == (uint8_t *)display && w == 1280 && h == 960 && pitch == 5120 && bpp == 32);
    CHECK(display[0] == paint && display[16 * w + 16] == picture[0]);
    CHECK(protected_pixels == 1 && scene_frames == 1 && selected == 0);
    CHECK(!om_picture(source, 640, 480, 640, 32, palette));
    scenes[1] = scenes[0];
    nscenes = 2;
    CHECK(!om_picture(source, 640, 480, 640, 8, palette)); /* Exact tie. */
    for (int i = 1; i < 5; ++i) {
        scenes[i] = scenes[0];
        CHECK(select_scene(i) && pair[OM_PIXELS] == paint);
    }
    CHECK(cache[0].id == 4 && next_slot == 1);
    CHECK(select_scene(2) && next_slot == 1);
    CHECK(!make_pair(name, 1) && !select_scene(0));
    CHECK(selected == 2 && cache[1].id == 1 && next_slot == 1);
    picture[10 * OM_WIDTH + 10] ^= 1;
    CHECK(!make_pair(name, 0) && !select_scene(0)); /* Grid changed since startup. */
    picture[10 * OM_WIDTH + 10] ^= 1;
    mask[3] = OM_HEIGHT;
    CHECK(!make_pair(name, 0) && select_scene(0));
    nscenes = 1;
    CHECK(!om_picture(source, 640, 480, 640, 8, palette)); /* Bounds, fail closed. */
    CHECK(!unlink(name));
    return __wrap_main(0, NULL);
}
