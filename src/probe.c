#include "openmib.h"
#include "le.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

static void print_index(const om_index *idx) {
    printf("{\"kind\":\"%s\",\"version\":\"1.00.%02u\"", idx->kind, (unsigned)idx->version_patch);
    if (idx->standalone.offset) {
        printf(",\"id\":%" PRIu32 ",\"offset\":%zu",
               idx->standalone.id, idx->standalone.offset);
    }
    if (idx->scene_count) {
        printf(",\"level\":\"%s\",\"start\":%" PRIu32 ",\"scenes\":[",
               idx->level, idx->start_shot);
        for (size_t i = 0; i < idx->scene_count; ++i) {
            const om_scene *s = &idx->scenes[i];
            printf("%s{\"id\":%" PRIu32 ",\"offset\":%zu,\"shots\":[",
                   i ? "," : "", s->id, s->offset);
            for (size_t k = 0; k < s->shot_count; ++k) {
                const om_shot *shot = &idx->shots[s->first_shot + k];
                printf("%s{\"id\":%" PRIu32 ",\"offset\":%zu}",
                       k ? "," : "", shot->id, shot->offset);
            }
            printf("]}");
        }
        printf("]");
    }
    puts("}");
}

static const char *bitmaps(const uint8_t *p, size_t n) {
    if (n < 6 || n > 2 * OM_MAX_FILE) return "invalid bitmap stream";
    size_t m = read32(p + 2);
    if (m > n) return "truncated first bitmap";
    om_bitmap_result r;
    const char *error = om_compare_bitmaps(p, m, p + m, n - m, &r);
    if (error) return error;
    printf("{\"width\":%zu,\"height\":%zu,\"palette_differences\":%zu,"
           "\"index_differences\":%zu,\"rgb_differences\":%zu,"
           "\"same_rgb_same_index\":%zu,\"same_rgb_new_index\":%zu,"
           "\"new_rgb_same_index\":%zu,\"new_rgb_new_index\":%zu}\n",
           r.width, r.height, r.palette_differences,
           r.counts[0][1] + r.counts[1][1], r.counts[1][0] + r.counts[1][1],
           r.counts[0][0], r.counts[0][1], r.counts[1][0], r.counts[1][1]);
    return NULL;
}

int main(int argc, char **argv) {
    if (argc > 2) {
        fprintf(stderr, "Usage: openmib-probe [path | --bitmaps] (default: binary stdin)\n");
        return 2;
    }
    int compare = argc == 2 && !strcmp(argv[1], "--bitmaps");
    FILE *input = argc == 2 && !compare ? fopen(argv[1], "rb") : stdin;
    if (!input) { perror("open"); return 2; }
#ifdef _WIN32
    if (input == stdin && _setmode(_fileno(stdin), _O_BINARY) == -1) return 2;
#endif
    size_t capacity = (compare ? 2u : 1u) * OM_MAX_FILE + 1;
    uint8_t *buffer = malloc(capacity);
    if (!buffer) { if (input != stdin) fclose(input); return 2; }
    size_t n = fread(buffer, 1, capacity, input);
    int failed = ferror(input);
    if (input != stdin) fclose(input);
    om_index idx;
    const char *error = failed ? "read failed" :
        compare ? bitmaps(buffer, n) : om_read_index(buffer, n, &idx);
    free(buffer);
    if (error) { fprintf(stderr, "%s\n", error); return 1; }
    if (!compare) print_index(&idx);
    return fflush(stdout) || ferror(stdout) ? 2 : 0;
}
