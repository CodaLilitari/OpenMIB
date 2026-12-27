/* All inputs are synthetic. Exercise the same 54-byte window used on saves. */
#include "openmib.h"
#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); return 1; } } while (0)

int main(void) {
    uint8_t data[63], guard[63];
    for (unsigned i = 0; i < sizeof data; ++i) data[i] = (uint8_t)(73u * i + 41u);
    om_weapon_settings w;
    CHECK(!om_read_weapon_settings(data, sizeof data, 3, &w));
    memset(guard, 0xcc, sizeof guard);
    for (unsigned end = 0; end < 57; ++end)
        CHECK(om_write_weapon_settings(guard, end, 3, &w));
    CHECK(om_write_weapon_settings(guard, sizeof guard, SIZE_MAX, &w));
    CHECK(om_write_weapon_settings(guard, OM_MAX_FILE+1u, 3, &w));
    CHECK(om_write_weapon_settings(NULL, sizeof guard, 3, &w));
    CHECK(om_write_weapon_settings(guard, sizeof guard, 3, NULL));
    for (unsigned i = 0; i < sizeof guard; ++i) CHECK(guard[i] == 0xcc);
    CHECK(!om_write_weapon_settings(guard, 57, 3, &w));
    CHECK(!memcmp(guard+3, data+3, 54));
    CHECK(guard[2] == 0xcc && guard[57] == 0xcc);

    /* Only the count and the transient marker change on an ordinary use. */
    w.ammo = 20;
    w.maximum = 99;
    w.byte_a = w.byte_b = 0;
    CHECK(!om_write_weapon_settings(data, sizeof data, 3, &w));
    for (uint32_t n = 20; n; --n) {
        CHECK(om_weapon_use(&w));
        CHECK(w.ammo == n-1 && w.byte_b == 1);
        CHECK(!om_write_weapon_settings(guard, sizeof guard, 3, &w));
        data[3] = (uint8_t)(n-1);
        data[16] = 1;
        CHECK(!memcmp(guard+3, data+3, 54));
        w.byte_b = 0; /* The caller clears the marker between uses. */
    }
    CHECK(!om_weapon_use(&w) && !w.ammo && !w.byte_b);
    CHECK(!om_weapon_use(NULL));
    CHECK(om_weapon_available(NULL) == 0);
    CHECK(!om_empty_trigger(NULL, 6));
    CHECK(om_empty_trigger(&w, 2) && om_empty_trigger(&w, UINT32_MAX));
    CHECK(!om_empty_trigger(&w, 4) && !om_empty_trigger(&w, 0));
    w.byte_a = 255;
    CHECK(om_weapon_available(&w) == 99 && !om_empty_trigger(&w, 6));
    w.maximum = 0;
    w.ammo = 20;
    CHECK(om_weapon_available(&w) == 0 && om_empty_trigger(&w, 6));
    w.byte_a = 0;
    CHECK(om_weapon_available(&w) == 20 && !om_empty_trigger(&w, 6));
    w.ammo = 0;
    w.maximum = 99;
    w.byte_a = 1;
    CHECK(om_weapon_use(&w) && !w.ammo && !w.byte_b);
    w.ammo = 8;
    CHECK(om_weapon_use(&w) && w.ammo == 8 && w.byte_b == 1);
    w.byte_a = 0;
    w.ammo = UINT32_MAX;
    CHECK(om_weapon_use(&w) && w.ammo == UINT32_MAX-1 && w.maximum == 99);
    return 0;
}
