#ifndef OPENMIB_MEDIA_HOST_H
#define OPENMIB_MEDIA_HOST_H
#include <stdint.h>

extern int om_device_rate, om_movie_hd;
const uint32_t *om_picture(const uint8_t *px, int w, int h, int pitch, int bpp,
                           const uint32_t *pal);
void om_capture(const uint8_t **px, int *w, int *h, int *pitch, int *bpp,
                const uint32_t *pal);
void om_master(const float *mix, int16_t *dest, int frames, float master);
void om_report(void);
#endif
