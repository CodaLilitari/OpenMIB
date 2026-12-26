/* Optional Linux observer only. Link to the external lifted reference.
   Guest layout applies to the two pinned x86 PC editions. All routines
   delegate to the originals and leave guest registers and memory alone. */
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>

extern uint8_t *g_mem_base;
extern uint32_t g_ecx, g_esp;

static uint32_t word(uint32_t address) {
    uint32_t value;
    memcpy(&value, g_mem_base + address, sizeof value);
    return value;
}

/* Associate a filled guest buffer with its observed file position. A short
   last read can leave the kernel cursor short of the full buffer capacity.
   Use bytes actually returned, and never seek to change the file position. */
struct fill {
    void *base;
    size_t size;
    off_t start;
};
enum { HISTORY = 32 };
static _Thread_local struct fill fills[HISTORY];
static _Thread_local unsigned next_fill;

extern ssize_t __real_read(int, void *, size_t);
ssize_t __wrap_read(int fd, void *dest, size_t count) {
    ssize_t n = __real_read(fd, dest, count);
    int saved = errno;
    off_t end = n > 0 ? lseek(fd, 0, SEEK_CUR) : -1;
    fills[next_fill++ % HISTORY] = (struct fill){
        dest, n > 0 ? (size_t)n : 0, n > 0 && end >= n ? end - n : -1
    };
    errno = saved;
    return n;
}

/* BinStream+0x12c points to the start/cursor pair. Report the ID position
   at Numbered_Read entry. Level tags precede it, standalone IDs have no tag. */
static int64_t id_offset(uint32_t stream) {
    uint32_t buffer = word(stream + 0x12c);
    uint32_t base = word(buffer), cursor = word(buffer + 4);
    for (unsigned i = 0; i < HISTORY; ++i) {
        const struct fill *f = &fills[(next_fill - 1 - i) % HISTORY];
        if (f->base != g_mem_base + base) continue;
        if (f->start < 0 || cursor < base || cursor - base > f->size) return -1;
        return f->start + (cursor - base);
    }
    return -1;
}

/* Report the value just assigned by Numbered_Read. Waiting for the entire
   scene reader to return would put its nested shots ahead of their scene. */
static _Thread_local const char *pending;
static _Thread_local uint32_t receiver;
extern void __real_sub_004114E0(void);
void __wrap_sub_004114E0(void) {
    const char *kind = pending;
    if (!kind || receiver != g_ecx) {
        __real_sub_004114E0();
        return;
    }
    pending = NULL;
    uint32_t object = g_ecx;
    int64_t offset = id_offset(word(g_esp + 4));
    __real_sub_004114E0();
    int saved = errno;
    fprintf(stderr, "[openmib] %s id=%" PRIu32 " offset=%" PRId64 "\n",
            kind, word(object + 0x10), offset);
    errno = saved;
}

static void observe(const char *kind, void (*reader)(void)) {
    pending = kind;
    receiver = g_ecx;
    reader();
    if (pending) {
        fprintf(stderr, "[openmib] missing %s\n", pending);
        pending = NULL;
    }
}

#define OBSERVE(function, name)                                        \
    extern void __real_##function(void);                               \
    void __wrap_##function(void) { observe(name, __real_##function); }

#ifdef OM_EN
OBSERVE(sub_00442CA0, "scene")
#elif defined(OM_IT)
OBSERVE(sub_00442D80, "scene")
#else
#error Select OM_EN or OM_IT using the verified build
#endif
OBSERVE(sub_00405D60, "shot")
