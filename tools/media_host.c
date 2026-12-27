/* Media adapter for an owner's separate reference build. No guest patches. */
#define _GNU_SOURCE
#include "media_host.h"
#include "openmib_media.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
#include <sys/stat.h>
#include <unistd.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <io.h>
/* Use an ordinary binary file handle. Refuse linked replacement files
   even if the path changes after the Python verifier has checked it. */
static int scene_open(const char *path) {
    wchar_t wide[1024];
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, -1, wide, 1024)) return -1;
    HANDLE h = CreateFileW(wide, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                           FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (h == INVALID_HANDLE_VALUE) return -1;
    BY_HANDLE_FILE_INFORMATION info;
    int fd = -1;
    if (GetFileType(h) == FILE_TYPE_DISK && GetFileInformationByHandle(h, &info) &&
        !(info.dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)))
        fd = _open_osfhandle((intptr_t)h, _O_RDONLY | _O_BINARY | _O_NOINHERIT);
    if (fd < 0) CloseHandle(h);
    return fd;
}

static int scene_path(const char *s) {
    return ((s[0] >= 'A' && s[0] <= 'Z') || (s[0] >= 'a' && s[0] <= 'z')) &&
           s[1] == ':' && (s[2] == '/' || s[2] == '\\');
}

/* A scene descriptor belongs to one read_scene invocation. */
static ssize_t read_at(int fd, void *data, size_t bytes, off_t offset) {
    if (_lseeki64(fd, offset, SEEK_SET) != offset || bytes > (33u << 20)) return -1;
    return _read(fd, data, (unsigned)bytes);
}
#else
#define scene_open(path) open((path), O_RDONLY | O_NOFOLLOW | O_CLOEXEC)
#define scene_path(s) ((s)[0] == '/')
#define read_at pread
#endif

enum { MAX_FILES = 4096, MAX_SCENES = 1024 };
struct asset {
    char key[240], path[1024];
    int audio;
};
struct scene {
    struct asset file;
    uint32_t fingerprint[OM_SAMPLES];
};
static struct asset files[MAX_FILES];
static struct scene scenes[MAX_SCENES];
static int nfiles, nscenes;
static int selected = -1;
static _Atomic size_t audio_hits, page_hits;
static size_t presentations, scene_frames;
static const uint32_t *pair;
static uint32_t *rgb, *display, *guarded;
static size_t pair_size, protected_pixels;
static enum om_filter filter;
static struct om_bus bus;

int om_device_rate = 44100;
int om_movie_hd;

static int compare(const void *a, const void *b) {
    return strcmp(((const struct asset *)a)->key, ((const struct asset *)b)->key);
}

#define PAIR_BYTES (5u * OM_PIXELS * sizeof(uint32_t))
struct scene_header {
    char magic[8];
    uint32_t bytes;
    uint32_t samples[OM_SAMPLES];
};
_Static_assert(sizeof(struct scene_header) == 3084, "scene header layout");
struct cached {
    uint32_t *pixels;
    size_t bytes;
    int id;
};
static struct cached cache[4];
static size_t next_slot;

/* Startup reads just the matching grid. On demand, bound both the compressed
   input and the output, then compare the grid to the actual decoded picture. */
static int read_scene(struct scene *s, struct cached *output) {
    struct scene_header header;
    struct stat st;
    int fd = scene_open(s->file.path);
    if (fd < 0) return 0;
    int ok = 0;
    uint8_t *block = NULL;
    uint32_t *pixels = NULL;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size <= (off_t)sizeof header ||
        st.st_size > (33 << 20) || read_at(fd, &header, sizeof header, 0) != (ssize_t)sizeof header ||
        memcmp(header.magic, "OMPAIR1", 8) || header.bytes < PAIR_BYTES ||
        header.bytes > (32u << 20) || header.bytes % 4) goto done;
    if (!output) {
        memcpy(s->fingerprint, header.samples, sizeof header.samples);
        ok = 1;
        goto done;
    }
    size_t packed = (size_t)st.st_size - sizeof header;
    block = malloc(packed);
    pixels = malloc(header.bytes);
    if (!block || !pixels ||
        read_at(fd, block, packed, sizeof header) != (ssize_t)packed) goto done;
    uLongf bytes = header.bytes;
    uLong consumed = packed;
    if (uncompress2((Bytef *)pixels, &bytes, block, &consumed) != Z_OK ||
        consumed != packed || bytes != header.bytes) goto done;
    om_fingerprint(header.samples, pixels);
    if (memcmp(header.samples, s->fingerprint, sizeof header.samples)) goto done;
    free(output->pixels);
    output->pixels = pixels;
    output->bytes = header.bytes;
    pixels = NULL;
    ok = 1;
done:
    free(block);
    free(pixels);
    close(fd);
    return ok;
}

static int select_scene(int candidate) {
    struct cached *slot = NULL;
    for (size_t i = 0; i < sizeof cache / sizeof cache[0]; ++i)
        if (cache[i].pixels && cache[i].id == candidate) slot = &cache[i];
    if (!slot) {
        slot = &cache[next_slot];
        if (!read_scene(&scenes[candidate], slot)) return 0;
        next_slot = (next_slot + 1) % (sizeof cache / sizeof cache[0]);
        slot->id = candidate;
    }
    selected = candidate;
    pair = slot->pixels;
    pair_size = slot->bytes;
    return 1;
}

static int read_plan(FILE *file) {
    char line[1400], region[8], trailing;
    int mix, picture;
    if (!fgets(line, sizeof line, file) ||
        sscanf(line, "OpenMIB 1 %7s %1d %1d %1d %c", region, &mix, &picture, &om_movie_hd, &trailing) != 4 ||
        strcmp(region, OM_REGION) || mix > 1 || picture > OM_SHADOWS || om_movie_hd > 1)
        return 0;
    if (mix) om_device_rate = OM_AUDIO_RATE;
    filter = (enum om_filter)picture;
    while (fgets(line, sizeof line, file)) {
        struct asset asset = {0};
        char kind[10], *eol = strchr(line, '\n');
        if (!eol) return 0;
        *eol = 0;
        if (sscanf(line, "%9s\t%239s\t%1023[^\t\r\n]%c", kind, asset.key, asset.path, &trailing) != 3 ||
            !scene_path(asset.path) || strstr(asset.key, "..") || strchr(asset.key, '\\')) return 0;
        if (!strcmp(kind, "scene")) {
            if (nscenes == MAX_SCENES || strncmp(asset.key, "art/", 4)) return 0;
            scenes[nscenes].file = asset;
            if (!read_scene(&scenes[nscenes], NULL)) return 0;
            ++nscenes;
        } else {
            asset.audio = !strcmp(kind, "audio");
            const char *suffix = strrchr(asset.key, '.');
            if (nfiles == MAX_FILES || !suffix) return 0;
            if (asset.audio) {
                if (!mix || strncmp(asset.key, "audio/", 6) || strcmp(suffix, ".wav")) return 0;
            } else if (strcmp(kind, "page") || strncmp(asset.key, "art/3d/textures/", 16) ||
                       strcmp(suffix, ".bmp")) return 0;
            files[nfiles++] = asset;
        }
    }
    if (ferror(file)) return 0;
    qsort(files, (size_t)nfiles, sizeof files[0], compare);
    for (int i = 1; i < nfiles; i++)
        if (!compare(&files[i-1], &files[i])) return 0;
    if (filter || nscenes) {
        rgb = malloc(OM_PIXELS * sizeof *rgb);
        display = malloc(4 * OM_PIXELS * sizeof *display);
        if (nscenes) guarded = malloc(OM_PIXELS * sizeof *guarded);
        if (!rgb || !display || (nscenes && !guarded)) return 0;
    }
    return 1;
}

/* The normal mapping still handles case, missing files, CD reads and saves.
   Redirect only existing C-drive names in the verified table. */
extern int __real_hle_host_path(const char *, char *, size_t);
int __wrap_hle_host_path(const char *guest, char *out, size_t length) {
    int result = __real_hle_host_path(guest, out, length);
    int saved = errno;
    if (result && nfiles && guest && out && (guest[0] == 'C' || guest[0] == 'c') &&
        guest[1] == ':' && (guest[2] == '\\' || guest[2] == '/')) {
        struct asset query;
        const char *src = guest + 3;
        size_t n = strlen(src);
        if (n < sizeof query.key) {
            for (size_t j = 0; j <= n; j++) {
                char c = src[j];
                query.key[j] = c == '\\' ? '/' : c >= 'A' && c <= 'Z' ? (char)(c + 32) : c;
            }
            const struct asset *hit = bsearch(&query, files, (size_t)nfiles, sizeof files[0], compare);
            if (hit && strlen(hit->path) < length) {
                strcpy(out, hit->path);
                if (hit->audio) audio_hits++;
                else page_hits++;
            }
        }
    }
    errno = saved;
    return result;
}


static int identify(void) {
    uint32_t samples[OM_SAMPLES];
    unsigned best = 0, runner_up = 0;
    int candidate = -1;
    om_fingerprint(samples, rgb);
    for (int i = 0; i < nscenes; i++) {
        unsigned score = om_match(samples, scenes[i].fingerprint);
        if (score > best) {
            runner_up = best;
            best = score;
            candidate = i;
        } else if (score > runner_up) runner_up = score;
    }
    if (best < 550 || best - runner_up < 50) return 0;
    if (candidate != selected) {
        if (!select_scene(candidate)) {
            fprintf(stderr, "[om-media] failed to load %s\n", scenes[candidate].file.key);
            return 0;
        }
        fprintf(stderr, "[om-media] backdrop=%s score=%u/1000\n", scenes[selected].file.key, best);
    }
    return 1;
}

/* After the two images, each optional mask is a bounded little-endian
   (x, y, width, height) header followed by width * height BGRA words. */
static const uint32_t *reference(void) {
    if (pair_size == PAIR_BYTES) return pair;
    memcpy(guarded, pair, OM_PIXELS * sizeof *guarded);
    size_t at = 5 * OM_PIXELS, length = pair_size / 4;
    while (at < length) {
        if (length - at < 4) return NULL;
        size_t x = pair[at], y = pair[at+1], w = pair[at+2], h = pair[at+3];
        at += 4;
        if (!w || !h || x >= OM_WIDTH || y >= OM_HEIGHT ||
            w > OM_WIDTH - x || h > OM_HEIGHT - y || w * h > length - at) return NULL;
        protected_pixels += om_guard_cel(guarded, rgb, pair + at, x, y, w, h);
        at += w * h;
    }
    return guarded;
}

const uint32_t *om_picture(const uint8_t *px, int w, int h, int pitch, int bpp,
                           const uint32_t *pal) {
    if (!display || bpp != 8 || w != OM_WIDTH || h != OM_HEIGHT || pitch < w ||
        !om_expand_indexed(rgb, px, (size_t)pitch, pal)) return NULL;
    int saved = errno;
    int match = nscenes && identify();
    errno = saved;
    if (!match && !filter) return NULL;
    const uint32_t *source = match ? reference() : NULL;
    if (!source && !filter) return NULL;
    size_t n = om_present2x(display, rgb, filter, source,
                            match ? pair + OM_PIXELS : NULL);
    if (n) scene_frames++;
    presentations++;
    return display;
}

void om_capture(const uint8_t **px, int *w, int *h, int *pitch, int *bpp,
                const uint32_t *pal) {
    const uint32_t *img = om_picture(*px, *w, *h, *pitch, *bpp, pal);
    if (img) {
        *px = (const uint8_t *)img;
        *w = 2 * OM_WIDTH;
        *h = 2 * OM_HEIGHT;
        *pitch = 8 * OM_WIDTH;
        *bpp = 32;
    }
}

static _Atomic uint64_t overs;
void om_master(const float *mix, int16_t *dest, int frames, float master) {
    static float scratch[8192];
    om_limit48(&bus, mix, dest, (size_t)frames, 2, master, scratch);
    overs = bus.overs;
}

void om_report(void) {
    fprintf(stderr, "[om-media] rate=%d audio=%zu pages=%zu pictures=%zu scenes=%zu protected=%zu overs=%llu\n",
            om_device_rate, (size_t)audio_hits, (size_t)page_hits, presentations, scene_frames,
            protected_pixels, (unsigned long long)overs);
}

extern int __real_main(int, char **);
int __wrap_main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--openmib-media-info")) {
        puts("OpenMIB 1 " OM_REGION);
        return 0;
    }
#ifdef _WIN32
    if (argc == 4 && !strcmp(argv[1], "--openmib-save-path")) {
        extern void hle_set_drive(char, const char *);
        extern void hle_set_overlay(const char *, const char *);
        extern int hle_host_path_for_write(const char *, char *, size_t, int);
        char path[1024] = {0};
        hle_set_drive('C', argv[2]);
        hle_set_overlay(argv[2], argv[3]);
        hle_host_path_for_write("C:\\SAVES\\Save0000.MiB", path, sizeof path, 0);
        puts(path);
        return 0;
    }
#endif
    const char *config = getenv("OPENMIB_MEDIA");
    if (config && *config) {
        FILE *file = fopen(config, "r");
        int ok = file && read_plan(file);
        if (file) fclose(file);
        if (!ok) {
            fprintf(stderr, "[om-media] invalid plan, use play_media.py\n");
            return 2;
        }
        fprintf(stderr, "[om-media] edition=%s rate=%d picture=%d movies=%d files=%d scenes=%d\n",
                OM_REGION, om_device_rate, filter, om_movie_hd, nfiles, nscenes);
    }
    int rc = __real_main(argc, argv);
    for (size_t i = 0; i < sizeof cache / sizeof cache[0]; i++) free(cache[i].pixels);
    free(guarded);
    free(display);
    free(rgb);
    return rc;
}
