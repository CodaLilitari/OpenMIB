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

static void store_le32(uint8_t *p, uint32_t value) {
    for (unsigned k = 0; k < 4; ++k) p[k] = (uint8_t)(value >> (8u*k));
}

const char *om_write_weapon_settings(uint8_t *data, size_t length, size_t offset,
                                     const om_weapon_settings *in) {
    uint8_t bytes[54];
    if (!data || !in || length > OM_MAX_FILE || offset > length || length - offset < sizeof bytes)
        return "invalid weapon settings window";
    store_le32(bytes, in->ammo);
    store_le32(bytes + 4, in->maximum);
    store_le32(bytes + 8, in->kickback_bits);
    bytes[12] = in->byte_a;
    bytes[13] = in->byte_b;
    store_le32(bytes + 14, in->variation);
    store_le32(bytes + 18, in->field18);
    memcpy(bytes + 22, in->effect, sizeof in->effect);
    memcpy(data + offset, bytes, sizeof bytes);
    return NULL;
}

uint32_t om_weapon_available(const om_weapon_settings *weapon) {
    if (!weapon) return 0;
    return weapon->byte_a ? weapon->maximum : weapon->ammo;
}

int om_empty_trigger(const om_weapon_settings *weapon, uint32_t actor_flags) {
    return weapon && (actor_flags & 2u) && !om_weapon_available(weapon);
}

int om_weapon_use(om_weapon_settings *weapon) {
    if (!weapon) return 0;
    /* Empty and unlimited is a distinct early success in the PC routine.
       Only the nonempty path marks the weapon active. No pickup clamping. */
    if (!weapon->ammo) return weapon->byte_a != 0;
    if (!weapon->byte_a) --weapon->ammo;
    weapon->byte_b = 1;
    return 1;
}
