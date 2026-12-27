/* Shared checks for the measured PC pistol. Input is live guest state in
   the pinned reference. The portable library does not use guest addresses. */
#ifndef OM_WEAPON_GUEST_H
#define OM_WEAPON_GUEST_H
#include "guest_buffer.h"

#if defined(OM_EN)
#define USE sub_0042F930
#define ATTACH sub_00443982
#define START_FX sub_00423C60
enum { USE_PC = 0x42f930, CALLER = 0x42cf50, PLAYER = 0x4533b8, WEAPON = 0x4532d0 };
#elif defined(OM_IT)
#define USE sub_0042F920
#define ATTACH sub_00443A62
#define START_FX sub_00423C80
enum { USE_PC = 0x42f920, CALLER = 0x42cf40, PLAYER = 0x4544f0, WEAPON = 0x4542b8 };
#else
#error Select the PC edition
#endif
#define SHOW_FX sub_00425870
#define JOIN(a,b) a##b
#define REAL(x) JOIN(__real_,x)
#define WRAP(x) JOIN(__wrap_,x)

enum {
    EQUIPPED = 5256, ROUNDS = 5000, MAXIMUM = 5004, KICK = 5008, UNLIMITED = 5012,
    ACTIVE = 5016, VARIANT = 5020, PARENT = 5024, FIELD18 = 5028, CHILD = 5032,
    FX = 5036, EFFECT_NAME = 5040, EFFECT_FLAGS = 92, CLUMP = 48
};

#define PISTOL_KEY UINT64_C(0xaa657dc8b2fb1633)

/* Pointer arithmetic is for the pinned guest address space. These checks
   constrain a call made by the running game. They are not a file parser. */
static inline int span(uint32_t p, uint32_t n) {
    return p && p <= UINT32_MAX - n;
}

static inline uint64_t append(uint64_t seed, const void *data, size_t size) {
    const uint8_t *p = data;
    for (size_t i = 0; i < size; ++i) seed = (seed ^ p[i]) * UINT64_C(1099511628211);
    return seed;
}

static inline int separate(const uint32_t areas[][2], size_t count) {
    for (size_t i = 0; i < count; ++i) {
        if (!span(areas[i][0], areas[i][1])) return 0;
        for (size_t j = 0; j < i; ++j)
            if (overlap(areas[i][0],areas[i][1],areas[j][0],areas[j][1])) return 0;
    }
    return 1;
}

static inline void put_word(uint32_t at, uint32_t n) {
    memcpy(host(at),&n,4);
}

static inline int pistol_settings(uint32_t w, uint64_t effect_key) {
    return load_word(w+MAXIMUM) == 99 &&
           !load_word(w+KICK) && !load_word(w+UNLIMITED) && !load_word(w+ACTIVE) &&
           load_word(w+VARIANT) == 2 && load_word(w+FIELD18) == 3 &&
           append(UINT64_C(14695981039346656037),host(w+EFFECT_NAME),32) == effect_key;
}

#endif
