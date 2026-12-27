/* Exercise the two optional schedules without SDL, a guest, files or sleeps. */
#include "../tools/replay_audio.c"
#include "../tools/replay_timer.c"
#include <sys/wait.h>
#include <unistd.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "line %d\n", __LINE__); _Exit(1); } } while (0)

static int mixed, calls;
static const char *driver = "dummy";
static unsigned now_ms;
static const win32hle_shim *registered;
uint32_t g_eax, args32[5] = {250, 250, CALLBACK_VA, 100, 1};

const char *SDL_GetCurrentAudioDriver(void) { return driver; }
int SDL_GetAudioDeviceStatus(SDL_AudioDeviceID dev) { return dev == 2 ? SDL_AUDIO_PAUSED : 0; }

SDL_AudioDeviceID __real_SDL_OpenAudioDevice(const char *name, int capture,
                                            const SDL_AudioSpec *want, SDL_AudioSpec *have, int flags) {
    CHECK(!name && !capture && !flags);
    *have = *want;
    have->size = 4096;
    return 2;
}

static void mix(void *data, Uint8 *output, int length) {
    CHECK(data == &mixed && length == 4096);
    memset(output, 123, (size_t)length);
    mixed++;
    errno = EINVAL;
}

static void read_clock(void) { g_eax = now_ms; }
static void unused(void) { _Exit(2); }
const win32hle_shim win32hle_winmm[] = {
    {"timeGetTime", read_clock}, {"timeSetEvent", unused}, {"timeKillEvent", unused},
    {"unrelated", unused}, {NULL, NULL}
};
int __real_win32hle_register(const win32hle_shim *table) {
    registered = table;
    return 4;
}

uint32_t hle_call_guest(uint32_t addr, int n, const uint32_t *args) {
    CHECK(om_in_timer() && addr == CALLBACK_VA && n == 5);
    CHECK(args[0] == (calls < 2 ? 1u : 2u) && args[2] == 100);
    CHECK(!args[1] && !args[3] && !args[4]);
    registered[0].fn();  /* Reading time from a callback cannot fire another. */
    calls++;
    return 0;
}

static void invalid(int which) {
    pid_t child = fork();
    CHECK(child >= 0);
    if (child == 0) {
        if (which == 0) {
            driver = "speaker";
            SDL_AudioSpec want = {44100, AUDIO_S16SYS, 2, 1024, 0, mix, &mixed}, have;
            __wrap_SDL_OpenAudioDevice(NULL, 0, &want, &have, 0);
        } else {
            args32[which-1] = 0;
            registered[1].fn();
        }
        _Exit(3);
    }
    int status = 0;
    CHECK(waitpid(child, &status, 0) == child && WIFEXITED(status));
    CHECK(WEXITSTATUS(status) == (which ? 93 : 92));
}

int main(void) {
    CHECK(__wrap_win32hle_register(win32hle_winmm) == 4);
    CHECK(registered != win32hle_winmm && registered[3].fn == unused && !registered[4].name);
    for (int i = 0; i <= 5; ++i) invalid(i);
    CHECK(!om_audio_finish() && !om_timer_finish());
    SDL_AudioSpec want = {44100, AUDIO_S16SYS, 2, 1024, 0, mix, &mixed}, have;
    CHECK(__wrap_SDL_OpenAudioDevice(NULL, 0, &want, &have, 0) == 2);
    __wrap_SDL_PauseAudioDevice(2, 0);
    errno = EBUSY;
    for (uint64_t tick = 1; tick <= 20001; ++tick) om_audio_tick(tick, 50000);
    CHECK(mixed == 43 && errno == EBUSY && om_audio_finish());
    registered[1].fn();
    CHECK(g_eax == 1);
    for (now_ms = 1000; now_ms <= 1500; ++now_ms) {
        registered[0].fn();
        CHECK(g_eax == now_ms && (unsigned)calls == (now_ms-1000)/250);
    }
    args32[0] = 1;
    registered[2].fn();
    now_ms = 3000;
    registered[0].fn();
    CHECK(calls == 2);
    args32[0] = 250;
    registered[1].fn();
    CHECK(g_eax == 2);
    registered[0].fn();
    now_ms += 250;
    registered[0].fn();
    CHECK(calls == 3 && om_timer_finish());
    return 0;
}
