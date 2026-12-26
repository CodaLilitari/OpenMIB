/* Exercise both adapter paths with a synthetic 512-byte machine. */
#include "../tools/buffer_bridge.c"

#define CHECK(e) do { if (!(e)) { fprintf(stderr, "line %d: %s\n", __LINE__, #e); return 1; } } while (0)
enum { BUF = 24, BASE = 100, POS = 103, LAST = 125, DEST = 201, SP = 301 };
static unsigned char machine[512];
static int invoked, accept, disturb;

static void put(uint32_t address, uint32_t value) {
    memcpy(machine + address, &value, 4);
}

static void prepare(uint32_t dest, uint32_t n) {
    memset(machine, 0xcc, sizeof machine);
    for (uint32_t i = BASE; i < LAST; ++i) machine[i] = (uint8_t)i;
    g_mem_base = (ptrdiff_t)(uintptr_t)machine;
    g_eax = g_edx = g_cur_func = g_flag_k = g_flag_a = g_flag_b = 0;
    g_ebx = 0x1122; g_ebp = 0x3344; g_esi = 0x5566; g_edi = 0x7788;
    g_ecx = BUF; g_esp = SP; g_flag_cf = 1;
    put(BUF, BASE); put(BUF + 4, POS); put(BUF + 8, LAST);
    put(SP + 4, dest); put(SP + 8, n);
    invoked = accept = disturb = 0;
    errno = EBUSY;
}

/* Independent expectations for this fixture only. Invalid inputs return
   before touching any address supplied by the test. */
void __real_sub_004031A0(void) {
    invoked++;
    if (!accept) return;
    uint32_t n = load_word(SP + 8);
    for (uint32_t i = 0; i < n; ++i) machine[DEST + i] = (uint8_t)(POS + i);
    g_eax = n; g_edx = BUF; g_ecx = POS + n; g_esp = SP + 12;
    g_cur_func = 0x004031a0;
    g_flag_a = POS; g_flag_b = n; g_flag_k = FK_ADD; g_flag_cf = 0;
    put(SP - 8, 0x7788); put(SP - 4, 0x5566);
    put(BUF + 4, POS + n);
    if (disturb == 1) machine[DEST] ^= 1;
    if (disturb == 2) ++g_ebp;
    if (disturb == 3) ++g_flag_a;
    if (disturb == 4) put(SP - 4, 0);
}

_Noreturn void __real__exit(int code) { _Exit(code); }

int main(void) {
    uint64_t total = 0;
    for (uint32_t n = 0; n <= LAST - POS; ++n) {
        prepare(DEST, n);
        total += n;
        accept = 1;
        __wrap_sub_004031A0();
        CHECK(errno == EBUSY);
#ifdef OM_SHADOW
        CHECK(invoked == 1);
#else
        CHECK(!invoked);
#endif
        CHECK(!fallback && !mismatches && copied == n + 1 && bytes == total && calls == copied);
        CHECK(load_word(BUF) == BASE && load_word(BUF + 4) == POS + n && load_word(BUF + 8) == LAST);
        CHECK(g_eax == n && g_ecx == POS + n && g_edx == BUF && g_esp == SP + 12);
        CHECK(g_flag_a == POS && g_flag_b == n && g_flag_k == FK_ADD && !g_flag_cf);
        CHECK(g_esi == 0x5566 && g_edi == 0x7788 && g_ebx == 0x1122 && g_ebp == 0x3344);
        CHECK(load_word(SP - 4) == g_esi && load_word(SP - 8) == g_edi);
        CHECK(machine[DEST - 1] == 0xcc && machine[DEST + n] == 0xcc);
        CHECK(!memcmp(machine + POS, machine + DEST, n));
    }

    uint32_t invalid[][2] = {
        {DEST, LAST - POS + 1}, {DEST, UINT32_MAX}, {UINT32_MAX - 1, 4},
        {0, 1}, {POS + 1, 5}, {BUF - 2, 4}, {SP - 9, 2}, {SP + 9, 1}
    };
    for (size_t i = 0; i < sizeof invalid / sizeof invalid[0]; ++i) {
        prepare(invalid[i][0], invalid[i][1]);
        __wrap_sub_004031A0();
        CHECK(invoked == 1 && fallback == i + 1 && calls == fallback + copied);
        CHECK(load_word(BUF + 4) == POS && g_esp == SP && !mismatches);
    }
    prepare(DEST, 1); g_esp = 0; __wrap_sub_004031A0(); CHECK(invoked == 1);
    prepare(DEST, 1); g_ecx = 0; __wrap_sub_004031A0(); CHECK(invoked == 1);
    prepare(DEST, 1); put(BUF + 4, BASE - 1); __wrap_sub_004031A0(); CHECK(invoked == 1);
#ifdef OM_SHADOW
    for (int i = 1; i <= 4; ++i) {
        prepare(DEST, 4);
        accept = 1;
        disturb = i;
        __wrap_sub_004031A0();
        CHECK(mismatches == (unsigned)i);
    }
#endif
    return 0;
}
