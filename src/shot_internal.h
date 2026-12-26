#ifndef OM_SHOT_INTERNAL_H
#define OM_SHOT_INTERNAL_H
#include "openmib.h"

const char *om_shot_prefix(const uint8_t *data, size_t length, size_t id_offset,
                           size_t limit, om_shot_detail *out);
const char *om_shot_camera(om_stream *s, om_shot_detail *r);
#endif
