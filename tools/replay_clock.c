/* Test-only Linux clock for a pair of locally linked reference hosts.
   Calibrate the timeGetTime call site during WinMM startup. Advance only
   on that site's main-thread reads after calibration.
   Use a fixed test seed at the mapped CRT srand call. The system clock,
   shared libraries and watchdog run normally. Only the optional mixer
   experiment drives the reference audio callback on this clock. */
#define _POSIX_C_SOURCE 200809L
#include <stdatomic.h>
#include <errno.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <stddef.h>
#include <string.h>

#ifndef OM_TEST_CLOCK
#error Link only with a clock-enabled test binary
#endif

#ifdef OM_TEST_MIX
extern void om_audio_tick(uint64_t, uint64_t);
extern int om_audio_finish(void);
#endif

#ifdef OM_TEST_TIMER
extern int om_in_timer(void);
extern int om_timer_finish(void);
#endif

extern int __real_clock_gettime(clockid_t, struct timespec *);
extern uint64_t __real_hle_mono_ns(void);
extern uint32_t g_cur_func;

extern ptrdiff_t g_mem_base;
extern uint32_t g_esp;
static uint32_t seeded;

/* Keep the reference CRT and its generator. Pass the same argument to
   its initial srand in both lanes, then restore the cdecl argument. */
#if defined(OM_IT)
#define SEED_WRAP __wrap_sub_00444850
#define SEED_REAL __real_sub_00444850
#elif defined(OM_EN)
#define SEED_WRAP __wrap_sub_00444770
#define SEED_REAL __real_sub_00444770
#else
#error Choose the pinned edition
#endif
extern void SEED_REAL(void);
void SEED_WRAP(void) {
    const uint32_t input = 1;
    uint32_t old;
    uint8_t *arg = (uint8_t *)((uintptr_t)g_mem_base + g_esp + 4);
    memcpy(&old, arg, 4);
    memcpy(arg, &input, 4);
    ++seeded;
    SEED_REAL();
    memcpy(arg, &old, 4);
}

static pthread_t main_thread;
static int enabled;
static uint64_t samples;
static uint64_t step;
static uint32_t timer_site;
static uint64_t ticks;
static _Atomic uint64_t elapsed;
static uint64_t order = UINT64_C(14695981039346656037);

#ifdef OM_TEST_CURSOR
/* DirectSound interpolates between mixer callbacks when the guest asks for
   a play cursor. Sample the existing nanosecond timeline without advancing
   it. Only the local copy of hle_dsound.o links to these symbols. */
static _Atomic uint64_t cursor_samples, cursor_queries;
uint64_t om_replay_counter(void) {
    ++cursor_samples;
    return UINT64_C(3600000000000) + elapsed;
}

uint64_t om_replay_frequency(void) {
    ++cursor_queries;
    return UINT64_C(1000000000);
}
#endif

__attribute__((constructor)) static void setup(void) {
    const char *arg = getenv("OM_CLOCK_STEP_US");
    char *end = NULL;
    unsigned long us = arg ? strtoul(arg, &end, 10) : 0;
    if (!us || us > 1000 || !end || *end) {
        fprintf(stderr, "[openmib-clock] OM_CLOCK_STEP_US must be 1..1000\n");
        _Exit(90);
    }
    step = us * 1000u;
    main_thread = pthread_self();
    enabled = 1;
}

/* Loading can pump the input script from a secondary thread. Give those
   observers the same virtual instant without advancing the main timeline. */
uint64_t __wrap_hle_mono_ns(void) {
    if (!enabled || pthread_equal(main_thread, pthread_self()))
        return __real_hle_mono_ns();
    return UINT64_C(3600000000000) + elapsed;
}

int __wrap_clock_gettime(clockid_t id, struct timespec *result) {
    if (!enabled || id != CLOCK_MONOTONIC || !pthread_equal(main_thread, pthread_self()))
        return __real_clock_gettime(id, result);

    /* The relative site offset and guest routine give a quick diagnostic
       for changes in poll order between like-for-like object layouts. */
    uint32_t site = (uint32_t)((uintptr_t)__builtin_return_address(0) - (uintptr_t)&__real_hle_mono_ns);
    uint64_t tag = ((uint64_t)site << 32) | g_cur_func;
    order = (order ^ tag) * UINT64_C(1099511628211);
    /* WinMM_Timer_Start on the pinned builds waits for a callback on a
       real thread. Let that thread run during the multimedia self-test. */
    ++samples;
    uint64_t ns = UINT64_C(3600000000000) + elapsed;
#ifdef OM_TEST_TIMER
    if (om_in_timer()) {
        /* A callback can read the clock without advancing or re-entering it. */
        result->tv_sec = (time_t)(ns / 1000000000u);
        result->tv_nsec = (long)(ns % 1000000000u);
        return 0;
    }
#endif
    if (g_cur_func == 0x004085c0u) {
        if (!site || (timer_site && timer_site != site)) {
            fprintf(stderr, "[openmib-clock] inconsistent timer site\n");
            _Exit(91);
        }
        timer_site = site;
#ifndef OM_TEST_TIMER
        int saved = errno;
        struct timespec delay = {0, 1000000};
        while (nanosleep(&delay, &delay) && errno == EINTR) {}
        errno = saved;
#endif
        elapsed += 1000000u;
    } else if (!timer_site || timer_site == site) {
        if (timer_site) {
            ++ticks;
#ifdef OM_TEST_MIX
            om_audio_tick(ticks, step);
#endif
        }
        elapsed += step;
    }
    result->tv_sec = (time_t)(ns / 1000000000u);
    result->tv_nsec = (long)(ns % 1000000000u);
    return 0;
}

/* The action observer samples the game clock without advancing it. */
uint64_t om_clock_ticks(void) {
    return ticks;
}

int om_clock_finish(void) {
    if (!pthread_equal(main_thread, pthread_self()) || !samples || !ticks) return 0;
#ifdef OM_TEST_MIX
    if (!om_audio_finish()) return 0;
#endif
#ifdef OM_TEST_TIMER
    if (!om_timer_finish()) return 0;
#endif
#ifdef OM_TEST_CURSOR
    if (!cursor_samples || cursor_queries > cursor_samples) return 0;
    fprintf(stderr, "[openmib-cursor] samples=%" PRIu64 " queries=%" PRIu64 "\n",
            (uint64_t)cursor_samples, (uint64_t)cursor_queries);
#endif
    fprintf(stderr, "[openmib-clock] step_us=%" PRIu64 " samples=%" PRIu64
            " order=%016" PRIx64 " ticks=%" PRIu64 " seeded=%" PRIu32 "\n",
            step / 1000, samples, order, ticks, seeded);
    return 1;
}
