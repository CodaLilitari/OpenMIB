/* Synthetic guest with unaligned records, fields, descriptor and stack. */
#include "../tools/inventory_bridge.c"

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); return 1; } } while (0)
enum { STREAM = 3, DESC = 315, BASE = 343, START = BASE + 7, OUT = 499, SP = 639 };
static uint8_t machine[700], expected[700];
static unsigned invoked, disturb;
static int accept;

static void put(uint8_t *p, unsigned offset, uint32_t value) {
    memcpy(p + offset, &value, 4);
}

static void setup(unsigned pos, unsigned n, unsigned end) {
    memset(machine, 0xaa, sizeof machine);
    for (unsigned i = 0; i < 54; ++i) machine[START + i] = (uint8_t)(0x82u + 7 * i);
    put(machine, STREAM + 300, DESC);
    put(machine, DESC, BASE);
    put(machine, DESC + 4, START + pos);
    put(machine, DESC + 8, START + end);
    put(machine, SP + 4, OUT);
    put(machine, SP + 8, n);
    g_mem_base = (ptrdiff_t)(uintptr_t)machine;
    g_ecx = STREAM; g_esp = SP; g_edx = DESC;
    g_ebx = 17; g_esi = 18; g_edi = 19; g_ebp = 20;
    g_eax = g_cur_func = g_flag_a = g_flag_b = g_flag_k = g_flag_cf = 0;
    memcpy(expected, machine, sizeof expected);
    memcpy(expected + OUT, machine + START + pos, n);
    put(expected, DESC + 4, START + pos + n);
    uint32_t words[] = {START + end, 17, 18, 19, 20, n, OUT, 0, n, STREAM};
    for (unsigned i = 0; i < 10; ++i) put(expected, SP - 4 * (i + 1), words[i]);
    invoked = disturb = 0;
    accept = 0;
    errno = EAGAIN;
}

void __real_sub_00411BA0(void) {
    ++invoked;
    if (!accept) return;
    memcpy(machine, expected, sizeof machine);
    g_eax = 1; g_ecx = load_word(DESC + 4); g_esp = SP + 12; g_cur_func = 0x411ba0;
    g_flag_k = FK_ADD; g_flag_a = SP - 4; g_flag_b = 4;
    if (disturb == 1) ++machine[OUT];
    if (disturb == 2) ++g_edx;
    if (disturb == 3) ++machine[DESC + 4];
    if (disturb == 4) ++machine[SP - 40];
    if (disturb == 5) ++machine[SP + 8];
    if (disturb == 6) ++machine[STREAM + 4];
    if (disturb == 7) ++g_flag_b;
    if (disturb == 8) ++machine[START];
    if (disturb) errno = EDOM;
}

int main(void) {
    for (int weapon = 0; weapon <= 1; ++weapon) {
        const unsigned widths[][8] = {{13, 4, 4, 4, 4, 4}, {4, 4, 4, 1, 1, 4, 4, 32}};
        unsigned end = weapon ? 54 : 37, pos = weapon ? 0 : 4;
        for (unsigned i = 0; i < (weapon ? 8u : 6u); ++i) {
            unsigned n = widths[weapon][i];
            setup(pos, n, end);
            accept = 1;
            om_inventory_field(weapon, i, 7 + end, NULL);
#ifdef OM_SHADOW
            CHECK(invoked == 1);
#else
            CHECK(!invoked);
#endif
            pos += n;
            CHECK(!different && !delegated && errno == EAGAIN);
            CHECK(!memcmp(machine, expected, sizeof machine));
            CHECK(g_eax == 1 && g_ecx == START + pos && g_edx == DESC && g_esp == SP + 12);
            CHECK(g_ebx == 17 && g_esi == 18 && g_edi == 19 && g_ebp == 20);
            CHECK(g_cur_func == 0x411ba0 && g_flag_k == FK_ADD && !g_flag_cf);
            CHECK(g_flag_a == SP - 4 && g_flag_b == 4);
        }
    }
    CHECK(icons == 6 && weapons == 8 && transferred == 87);

    for (unsigned i = 0; i < 18; ++i) {
        setup(4, 13, 37);
        switch (i) {
        case 0: put(machine, DESC + 8, START + 36); break;
        case 1: put(machine, DESC + 4, BASE + 3); break;
        case 2: put(machine, DESC + 4, START + 38); break;
        case 3: put(machine, SP + 4, START); break;
        case 4: put(machine, SP + 4, DESC + 11); break;
        case 5: put(machine, SP + 4, STREAM + 303); break;
        case 6: put(machine, SP + 4, SP - 52); break;
        case 7: put(machine, SP + 4, UINT32_MAX - 2); break;
        case 8: put(machine, SP + 8, 14); break;
        case 9: g_edx = 1; break;
        case 10: g_esp = 39; break;
        case 11: g_flag_cf = 1; break;
        case 12: g_ecx = UINT32_MAX - 2; break;
        case 13: put(machine, DESC, DESC + 8); break;
        case 14: put(machine, SP + 4, 0); break;
        case 15: put(machine, DESC + 8, UINT32_MAX); break;
        }
        uint8_t before[sizeof machine];
        memcpy(before, machine, sizeof machine);
        om_inventory_field(0, i == 16 ? 6 : 0, i == 17 ? 43 : 44, NULL);
        CHECK(invoked == 1 && delegated == i + 1 && !different && errno == EAGAIN);
        CHECK(!memcmp(before, machine, sizeof machine));
    }
    CHECK(icons == 6 && weapons == 8 && transferred == 87);
#ifdef OM_SHADOW
    for (unsigned i = 1; i <= 8; ++i) {
        setup(0, 4, 54);
        accept = 1;
        disturb = i;
        om_inventory_field(1, 0, 61, NULL);
        CHECK(different == i && invoked == 1 && errno == EDOM);
    }
#endif
    /* With one name byte left in the first fill the second fill starts
       with the last twelve name bytes and all twenty numeric bytes.
       Exercise every possible split within the thirteen-byte string. */
    unsigned rejected = delegated, errors = different;
    for (unsigned suffix = 1; suffix <= 12; ++suffix) {
        for (unsigned i = 1; i <= 5; ++i) {
            uint8_t name[13] = {0};
            unsigned pos = suffix + 4 * (i - 1), end = suffix + 20;
            setup(pos, 4, end);
            put(machine, DESC, START);
            put(expected, DESC, START);
            memcpy(name + 13 - suffix, machine + START, suffix);
            accept = 1;
            om_inventory_field(0, i, end, name);
            CHECK(!memcmp(machine, expected, sizeof machine));
            CHECK(different == errors && delegated == rejected);
#ifdef OM_SHADOW
            CHECK(invoked == 1);
#else
            CHECK(!invoked);
#endif
        }
    }
    CHECK(after_refill == 60 && icons == 66);
    for (unsigned i = 0; i < 6; ++i) {
        uint8_t name[13] = {0};
        setup(12, 4, 32);
        put(machine, DESC, START);
        memcpy(name + 1, machine + START, 12);
        if (i == 0) name[6] ^= 1;
        if (i == 1) put(machine, DESC + 8, START + 31);
        om_inventory_field(i == 2, i == 3 ? 0 : 1, i == 4 ? 31 : 32, i == 5 ? NULL : name);
        CHECK(invoked == 1 && delegated == ++rejected && different == errors);
    }
    CHECK(after_refill == 60 && icons == 66);
    return 0;
}
