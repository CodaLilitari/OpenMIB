/* Shared by the optional x86-64 reference adapters only. */
#ifndef OM_GUEST_BUFFER_H
#define OM_GUEST_BUFFER_H
#include "openmib.h"
#include "recomp_types.h"
#include <errno.h>
#include <inttypes.h>
#include <stdatomic.h>

#if defined(OM_SHADOW) == defined(OM_NATIVE)
#error Select exactly one of OM_SHADOW or OM_NATIVE
#endif

static inline uint8_t *host(uint32_t p) {
    return (uint8_t *)((uintptr_t)g_mem_base + p);
}

static inline uint32_t load_word(uint32_t p) {
    uint32_t result;
    memcpy(&result, host(p), sizeof result);
    return result;
}

static inline int overlap(uint32_t a, uint32_t n, uint32_t b, uint32_t m) {
    return n && m && (uint64_t)a + n > b && (uint64_t)b + m > a;
}

#endif
