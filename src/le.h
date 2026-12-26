#ifndef OPENMIB_LE_H
#define OPENMIB_LE_H
#include <stdint.h>

/* Internal helper. The caller provides four bytes, possibly unaligned. */
static inline uint32_t read32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
           (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
#endif
