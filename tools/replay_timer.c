/* Optional fixed-step Linux host experiment. Use the reference's registered
   WinMM time reader and its own guest callback. Restrict scheduling to the
   one measured periodic request and deliver it on the main thread. */
#include "win32hle.h"
#include <inttypes.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if !defined(OM_TEST_TIMER) || !defined(OM_TEST_CLOCK)
#error For synchronized replay hosts only
#endif
#if defined(OM_IT)
enum { CALLBACK_VA = 0x0041e9a0 };
#elif defined(OM_EN)
enum { CALLBACK_VA = 0x0041e990 };
#else
#error Choose a pinned edition
#endif

enum { PERIOD = 250, MAX_SHIMS = 128 };
static pthread_t owner;
static recomp_func_t read_time;
static uint32_t timer_id, user_data, due;
static uint64_t fired, order = UINT64_C(14695981039346656037);
static int armed, running;
extern int __real_win32hle_register(const win32hle_shim *);

static void unexpected(void) {
    fprintf(stderr, "[openmib-timer] unsupported WinMM request or schedule\n");
    _Exit(93);
}

int om_in_timer(void) { return running; }

static void start_timer(void) {
    if (!pthread_equal(owner, pthread_self()) || armed || running ||
        A32(0) != PERIOD || A32(1) != PERIOD || A32(2) != CALLBACK_VA ||
        !A32(3) || A32(4) != 1 || timer_id == UINT32_MAX) unexpected();
    user_data = A32(3);
    ++timer_id;
    armed = 1;
    due = 0;
    RET(timer_id, 5);
}

static void stop_timer(void) {
    if (!pthread_equal(owner, pthread_self()) || !armed || running || A32(0) != timer_id) unexpected();
    armed = 0;
    RET(0, 1);
}

static void pump_timer(void) {
    read_time();
    if (!armed || running || !pthread_equal(owner, pthread_self())) return;
    uint32_t now = g_eax;
    if (!due) {
        if (!now || now > UINT32_MAX - PERIOD) unexpected();
        due = now + PERIOD;
    }
    if (now < due) return;
    if (due > UINT32_MAX - PERIOD || now - due >= PERIOD) unexpected();
    uint32_t args[] = {timer_id, 0, user_data, 0, 0};
    order = (order ^ ((uint64_t)timer_id << 32 | now)) * UINT64_C(1099511628211);
    due += PERIOD;
    running = 1;
    hle_call_guest(CALLBACK_VA, 5, args);
    running = 0;
    if (g_eax != now) unexpected();
    ++fired;
}

int __wrap_win32hle_register(const win32hle_shim *table) {
    if (table != win32hle_winmm) return __real_win32hle_register(table);
    if (read_time) unexpected();
    owner = pthread_self();
    static win32hle_shim shims[MAX_SHIMS];
    int changed = 0;
    for (size_t i = 0; table[i].name; ++i) {
        if (i+1 >= MAX_SHIMS) unexpected();
        shims[i] = table[i];
        if (!strcmp(table[i].name, "timeGetTime")) {
            read_time = table[i].fn;
            shims[i].fn = pump_timer;
            changed |= 1;
        } else if (!strcmp(table[i].name, "timeSetEvent")) {
            shims[i].fn = start_timer;
            changed |= 2;
        } else if (!strcmp(table[i].name, "timeKillEvent")) {
            shims[i].fn = stop_timer;
            changed |= 4;
        }
    }
    if (changed != 7 || !read_time) unexpected();
    return __real_win32hle_register(shims);
}

int om_timer_finish(void) {
    if (running || !timer_id || fired < timer_id) return 0;
    fprintf(stderr, "[openmib-timer] period_ms=250 starts=%" PRIu32 " fired=%" PRIu64
            " order=%016" PRIx64 "\n", timer_id, fired, order);
    return 1;
}
