/* An artificial player, weapon and three guest callbacks. No game data. */
#include "../tools/weapon_bridge.c"
#define CHECK(x) do { if (!(x)) { fprintf(stderr,"line %d: %s\n",__LINE__,#x); abort(); } } while (0)

enum {
    ACTOR = 257, W = 5803, LEFT = 11203, RIGHT = 11703, LIGHT = 12001,
    A = 12601, B = 12901, SP = 14391
};
static uint8_t machine[15000], initial[15000];
static unsigned expect_outer, outer_calls, stages, perturb;
static uint64_t key;

static void write32(uint32_t where, uint32_t word) {
    memcpy(machine+where,&word,4);
}

static void reset(void) {
    memset(machine,0,sizeof machine);
    g_mem_base = (ptrdiff_t)(uintptr_t)machine;
    g_eax = 58; g_ebx = 19; g_ecx = W; g_edx = 1;
    g_esi = ACTOR; g_edi = 31; g_ebp = 101; g_esp = SP;
    g_cur_func = CALLER;
    g_flag_k = FK_ADD; g_flag_a = 67; g_flag_b = 18; g_flag_cf = 1;
    write32(ACTOR,PLAYER);
    write32(ACTOR+EQUIPPED,W);
    write32(W,WEAPON);
    write32(W+ROUNDS,20);
    write32(W+MAXIMUM,99);
    write32(W+VARIANT,2);
    write32(W+FIELD18,3);
    write32(W+PARENT,LEFT);
    write32(W+CHILD,RIGHT);
    write32(W+FX,LIGHT);
    write32(LIGHT+EFFECT_FLAGS,0x80);
    write32(LEFT+CLUMP,A);
    write32(RIGHT+CLUMP,B);
    write32(A,41);
    write32(B,92);
    memset(machine+W+EFFECT_NAME,0xd3,32);
    key = append(UINT64_C(14695981039346656037),machine+W+EFFECT_NAME,32);
    outer_calls = stages = perturb = expect_outer = 0;
    handled = delegated = mismatches = 0;
    errno = EAGAIN;
}

static void boundary(unsigned stage, unsigned args, uint32_t flags) {
    CHECK(!in_use && g_cur_func == USE_PC && g_esp == SP-8-4*args && !load_word(g_esp));
    CHECK(g_esi == W && load_word(SP-4) == ACTOR && load_word(W+ACTIVE) == 1);
    CHECK(g_flag_k == FK_TEST && !g_flag_cf && g_flag_a == flags && g_flag_b == flags);
    CHECK(++stages == stage);
}

void REAL(ATTACH)(void) {
    boundary(1,2,LIGHT);
    CHECK(g_ecx == A && g_eax == 41 && g_edx == 92);
    CHECK(load_word(g_esp+4) == 41 && load_word(g_esp+8) == 92);
    g_edx = 14; g_eax = 30; g_esp += 12;
}

void REAL(START_FX)(void) {
    boundary(2,3,30);
    CHECK(g_ecx == LIGHT && !load_word(g_esp+4) && load_word(g_esp+8) == 1);
    CHECK(load_word(g_esp+12) == 1 && g_edx == 14 && load_word(LIGHT+EFFECT_FLAGS) == 0x80);
    g_esp += 16;
}

void REAL(SHOW_FX)(void) {
    boundary(3,3,0x81);
    CHECK(g_ecx == LIGHT && !load_word(g_esp+4) && !load_word(g_esp+8));
    CHECK(load_word(g_esp+12) == 1 && load_word(LIGHT+EFFECT_FLAGS) == 0x81);
    g_esp += 16;
    g_ecx = 87; g_edx = 17; g_eax = 33; g_flag_a = 12; g_flag_b = 7;
    if (perturb) ++g_edi;
    errno = EDOM;
}

void REAL(USE)(void) {
    ++outer_calls;
    if (!expect_outer) {
        CHECK(!in_use);
        return;
    }
    /* Independent result for the shadow postcondition checks. */
    CHECK(in_use && g_ecx == W && g_esi == ACTOR && g_esp == SP);
    write32(W+ROUNDS,load_word(W+ROUNDS)-1);
    write32(W+ACTIVE,1);
    write32(SP-4,ACTOR);
    g_eax = 1; g_esp = SP+4; g_cur_func = USE_PC;
    if (perturb) ++g_ebx;
    errno = EDOM;
}

int main(void) {
    for (uint32_t n = 1; n <= 20; ++n) {
        reset();
        write32(W+ROUNDS,n);
        expect_outer = 1;
        dispatch(key);
        CHECK(handled == 1 && !delegated && !mismatches && !in_use && errno == EDOM);
        CHECK(load_word(W+ROUNDS) == n-1 && load_word(W+ACTIVE) == 1);
        CHECK(g_esp == SP+4 && g_eax == 1 && g_cur_func == USE_PC);
        CHECK(g_esi == ACTOR && g_edi == 31 && g_ebp == 101 && g_ebx == 19);
#ifdef OM_NATIVE
        CHECK(!outer_calls && stages == 3 && g_ecx == 87 && g_edx == 17);
        CHECK(g_flag_a == 12 && g_flag_b == 7);
#else
        CHECK(outer_calls == 1 && !stages);
#endif
    }
    reset();
    expect_outer = perturb = 1;
    dispatch(key);
    CHECK(handled == 1 && mismatches == 1 && !delegated && !in_use);

    for (unsigned n = 0; n < 23; ++n) {
        reset();
        switch (n) {
        case 0: g_cur_func = 0; break;
        case 1: g_esp = 19; break;
        case 2: write32(SP,5); break;
        case 3: g_ecx = UINT32_MAX-4; break;
        case 4: g_esi = 0; break;
        case 5: write32(ACTOR,0); break;
        case 6: write32(W,0); break;
        case 7: write32(ACTOR+EQUIPPED,W+2); break;
        case 8: write32(W+ROUNDS,0); break;
        case 9: write32(W+ROUNDS,21); break;
        case 10: write32(W+UNLIMITED,1); break;
        case 11: write32(W+ACTIVE,1); break;
        case 12: write32(W+KICK,1); break;
        case 13: write32(W+VARIANT,1); break;
        case 14: write32(W+FIELD18,1); break;
        case 15: write32(W+MAXIMUM,100); break;
        case 16: write32(W+PARENT,0); break;
        case 17: write32(W+CHILD,LEFT); break;
        case 18: write32(W+FX,W); break;
        case 19: write32(W+FX,SP-100); break;
        case 20: write32(A,0); break;
        case 21: write32(RIGHT+CLUMP,A); break;
        case 22: break; /* Wrong effect identity for the real entry point. */
        }
        memcpy(initial,machine,sizeof machine);
        if (n == 22) WRAP(USE)(); else dispatch(key);
        CHECK(outer_calls == 1 && delegated == 1 && !handled && !stages && !mismatches);
        CHECK(!memcmp(initial,machine,sizeof machine) && errno == EAGAIN && !in_use);
    }
    return 0;
}
