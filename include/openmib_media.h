#ifndef OPENMIB_MEDIA_H
#define OPENMIB_MEDIA_H

#include <stddef.h>
#include <stdint.h>

enum {
    OM_WIDTH = 640, OM_HEIGHT = 480, OM_PIXELS = OM_WIDTH * OM_HEIGHT,
    OM_SAMPLES = 32 * 24, OM_AUDIO_RATE = 48000,
    OM_MOVIE_WIDTH = 320, OM_MOVIE_HEIGHT = 240
};
enum om_filter { OM_POINT, OM_DETAIL, OM_SHADOWS };

/* The source palette has red in its low byte. All other images use 0xffRRGGBB.
   Each output buffer is separate from the inputs. All rows except indexed are tight. */
int om_expand_indexed(uint32_t *rgb, const uint8_t *indexed, size_t pitch,
                      const uint32_t *palette);

/* Fingerprints compare a sparse grid of visible, non-black points. Return a
   score in thousandths, or zero for a flat/insufficient reference. */
void om_fingerprint(uint32_t *samples, const uint32_t *rgb);
unsigned om_match(const uint32_t *samples, const uint32_t *reference);

/* Protect a matching indexed foreground in a working copy of the reference.
   Zero mask words are transparent. Other words contain opaque RGB. */
size_t om_guard_cel(uint32_t *reference, const uint32_t *rgb, const uint32_t *mask,
                    size_t x, size_t y, size_t width, size_t height);

/* Write 1280x960 pixels. Optional scene is a 640x480 original plus a 1280x960
   replacement. Only exact matches with an unchanged neighbourhood qualify.
   Returns the number of original pixels replaced, before scaling. */
size_t om_present2x(uint32_t *output, const uint32_t *rgb, enum om_filter mode,
                    const uint32_t *original, const uint32_t *replacement);

/* Packed RGB movie frames. Source 320x240, scratch 1280x240, output
   1280x960. No overlap. Timing and decoding are the caller's responsibility. */
void om_movie4x(uint32_t *out, const uint32_t *src, uint32_t *scratch);

/* The optional 48 kHz bus uses one gain per frame (one or two channels). Preserve gain
   across calls with a zero-initialized state. scratch holds frames floats. */
struct om_bus {
    float gain;
    float minimum;
    uint64_t overs;
};
void om_limit48(struct om_bus *state, const float *input, int16_t *pcm,
                size_t frames, size_t channels, float master, float *scratch);
#endif
