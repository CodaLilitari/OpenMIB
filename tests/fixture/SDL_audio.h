/* Minimal test double. No device or sound data required. */
#include <stdint.h>
typedef uint8_t Uint8;
typedef unsigned SDL_AudioDeviceID;
typedef struct {
    int freq, format, channels, samples, size;
    void (*callback)(void *, Uint8 *, int);
    void *userdata;
} SDL_AudioSpec;
enum { AUDIO_S16SYS = 16, SDL_AUDIO_PAUSED = 2 };
const char *SDL_GetCurrentAudioDriver(void);
int SDL_GetAudioDeviceStatus(SDL_AudioDeviceID device);
