#include "openmib.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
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

int main(int argc, char **argv) {
    if (argc > 2) {
        fprintf(stderr, "Usage: openmib-probe [path] (default: binary stdin)\n");
        return 2;
    }
    FILE *input = argc == 2 ? fopen(argv[1], "rb") : stdin;
    if (!input) { perror("open"); return 2; }
#ifdef _WIN32
    if (input == stdin && _setmode(_fileno(stdin), _O_BINARY) == -1) return 2;
#endif
    uint8_t *buffer = malloc(OM_MAX_FILE + 1);
    if (!buffer) { if (input != stdin) fclose(input); return 2; }
    size_t n = fread(buffer, 1, OM_MAX_FILE + 1, input);
    int failed = ferror(input);
    if (input != stdin) fclose(input);
    om_index idx;
    const char *error = failed ? "read failed" : om_read_index(buffer, n, &idx);
    free(buffer);
    if (error) { fprintf(stderr, "%s\n", error); return 1; }
    print_index(&idx);
    return fflush(stdout) || ferror(stdout) ? 2 : 0;
}
