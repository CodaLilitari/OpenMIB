/* Optional Linux headless experiment. Keep the SDL dummy device paused.
   Run the supplied output callback on the fixed game clock, discarding
   all samples. This does not measure sound quality or change SDL's clock. */
#include <SDL_audio.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <errno.h>

#if !defined(OM_TEST_MIX) || !defined(OM_TEST_CLOCK)
#error Requires the optional fixed-step mixer experiment
#endif

#ifdef OM_LINK_MEDIA
#include "media_host.h"
#define MIX_HZ om_device_rate
#else
#define MIX_HZ 44100
#endif

static SDL_AudioSpec device;
static SDL_AudioDeviceID id;
static int ready, started;
static uint64_t origin, blocks;
static uint64_t pcm_order = UINT64_C(14695981039346656037), full_scale;
static unsigned pcm_peak;
static pthread_t audio_owner;

static void reject(void) {
    fprintf(stderr, "[openmib-mix] unsupported device or callback sequence\n");
    _Exit(92);
}

extern SDL_AudioDeviceID __real_SDL_OpenAudioDevice(const char *, int,
                                                    const SDL_AudioSpec *, SDL_AudioSpec *, int);

SDL_AudioDeviceID __wrap_SDL_OpenAudioDevice(const char *name, int capture,
                                            const SDL_AudioSpec *want, SDL_AudioSpec *have, int flags) {
    const char *driver = SDL_GetCurrentAudioDriver();
    if (id || name || capture || flags || !want || !have || !driver || strcmp(driver, "dummy") ||
        !want->callback || want->freq != MIX_HZ || want->channels != 2 ||
        want->format != AUDIO_S16SYS || want->samples != 1024) reject();
    id = __real_SDL_OpenAudioDevice(name, capture, want, have, flags);
    if (!id || have->freq != want->freq || have->channels != want->channels ||
        have->format != want->format || have->samples != want->samples ||
        have->size != 4096 || SDL_GetAudioDeviceStatus(id) != SDL_AUDIO_PAUSED) reject();
    device = *want;
    audio_owner = pthread_self();
    return id;
}

void __wrap_SDL_PauseAudioDevice(SDL_AudioDeviceID dev, int pause) {
    if (!id || id != dev || ready || pause || !pthread_equal(audio_owner, pthread_self())) reject();
    ready = 1;
}

/* The first fixed tick after unpause establishes the epoch. Tick deltas
   are at most 1 ms. Integer frame accounting avoids callback drift. */
void om_audio_tick(uint64_t tick, uint64_t step_ns) {
    if (!ready) return;
    if (!started) {
        if (!pthread_equal(audio_owner, pthread_self())) reject();
        origin = tick;
        started = 1;
    }
    if (tick < origin || !step_ns || step_ns > 1000000 ||
        tick - origin > UINT64_MAX / (uint64_t)MIX_HZ / step_ns) reject();
    uint64_t due = (tick - origin) * step_ns * (uint64_t)MIX_HZ / UINT64_C(1024000000000);
    if (due == blocks) return;
    if (due != blocks + 1) reject();
    int saved = errno;
    int16_t discard[2048] = {0};
    device.callback(device.userdata, (Uint8 *)discard, sizeof discard);
    /* Fingerprint ordered stereo samples without retaining sound or writing
       buffers to disk. Count both signs of full scale, including -32768. */
    for (size_t i = 0; i < 2048; ++i) {
        unsigned mag = (unsigned)abs((int)discard[i]);
        if (mag > pcm_peak) pcm_peak = mag;
        if (mag >= 32767) ++full_scale;
        pcm_order = (pcm_order ^ (uint16_t)discard[i]) * UINT64_C(1099511628211);
    }
    ++blocks;
    errno = saved;
}

int om_audio_finish(void) {
    if (!started || !blocks || SDL_GetAudioDeviceStatus(id) != SDL_AUDIO_PAUSED) return 0;
    fprintf(stderr, "[openmib-mix] hz=%d frames=1024 origin=%" PRIu64 " blocks=%" PRIu64 "\n",
            MIX_HZ, origin, blocks);
    fprintf(stderr, "[openmib-pcm] order=%016" PRIx64 " peak=%u full_scale=%" PRIu64 "\n",
            pcm_order, pcm_peak, full_scale);
    return 1;
}
