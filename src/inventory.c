/* Bounded inventory values shared by the file probe and optional adapter. */
#include "openmib.h"
#include "le.h"
#include <string.h>

const char *om_read_icon(const uint8_t *data, size_t length, size_t offset, om_icon *out) {
    if (!data || !out || length > OM_MAX_FILE || offset > length || length - offset < 37)
        return "invalid icon window";
    const uint8_t *p = data + offset;
    om_icon r = {0};
    memcpy(r.name, p + 4, sizeof r.name);
    r.width = read32(p + 17);
    r.height = read32(p + 21);
    r.flag = read32(p + 25);
    r.x = read32(p + 29);
    r.y = read32(p + 33);
    *out = r;
    return NULL;
}

const char *om_read_weapon_settings(const uint8_t *data, size_t length, size_t offset,
                                    om_weapon_settings *out) {
    if (!data || !out || length > OM_MAX_FILE || offset > length || length - offset < 54)
        return "invalid weapon settings window";
    const uint8_t *p = data + offset;
    om_weapon_settings v = {0};
    v.ammo = read32(p);
    v.maximum = read32(p + 4);
    v.kickback_bits = read32(p + 8);
    v.byte_a = p[12];
    v.byte_b = p[13];
    v.variation = read32(p + 14);
    v.field18 = read32(p + 18);
    memcpy(v.effect, p + 22, sizeof v.effect);
    *out = v;
    return NULL;
}
