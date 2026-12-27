/* A changing callback and animation, synthetic addresses and no game files. */
#include <stdint.h>
#ifdef OM_NATIVE
typedef void (*recomp_func_t)(void);
static recomp_func_t recomp_resolve(uint32_t target);
static uint32_t trace[2], ntrace;
#define RECOMP_ICALL_TRACE(x) do { if (ntrace < 2) trace[ntrace++] = (x); } while (0)
#endif
#include "../tools/empty_trigger.c"
#define CHECK(x) do { if (!(x)) { fprintf(stderr,"line %d: %s\n",__LINE__,#x); abort(); } } while (0)
enum { P = 513, W = 6201, SP = 12805, OUT = 13005, IN = 13205, LIMIT = 13600 };
static uint8_t machine[SOUND_TABLE+32], entry[LIMIT];
static unsigned calls, stage, simulate, perturb;
static uint64_t key;

static void reset(void) {
    memset(machine,0,LIMIT);
    g_mem_base = (ptrdiff_t)(uintptr_t)machine;
    g_ecx = g_esi = P;
    g_eax = 17; g_edx = 23; g_esp = SP; g_cur_func = OLD_PC;
    g_ebx = 9; g_edi = 51; g_ebp = 77;
    g_flag_k = FK_TEST; g_flag_a = 6; g_flag_b = 6; g_flag_cf = 1;
    put_word(P,PLAYER);
    put_word(P+EQUIPPED,W);
    put_word(P+FLAGS,6);
    put_word(P+CALLBACK,OLD_PC);
    put_word(P+ANIMATION,OUT);
    put_word(P+96,20);
    put_word(P+100,40);
    put_word(P+108,50);
    put_word(OUT+INDEX,55);
    put_word(IN+INDEX,92);
    put_word(W,WEAPON);
    put_word(W+MAXIMUM,99);
    put_word(W+VARIANT,2);
    put_word(W+FIELD18,3);
    put_word(W+SOUND,SOUND_TABLE);
    put_word(SOUND_TABLE+SOUND_METHOD,PLAY_PC);
    key = append(UINT64_C(14695981039346656037),host(W+EFFECT_NAME),32);
    handled = other = delegated = mismatches = 0;
    stage = calls = simulate = perturb = 0;
#ifdef OM_NATIVE
    ntrace = 0;
#endif
    errno = EDOM;
}

void REAL(PLAY)(void) {
    CHECK(!pending && ++stage == 1 && g_esp == SP-60 && g_cur_func == CALLER);
    CHECK(g_eax == SOUND_TABLE && g_ecx == W+SOUND && !g_edx);
    CHECK(!load_word(SP-60) && !load_word(SP-56) && !load_word(SP-52));
    CHECK(load_word(P+FLAGS) == 2 && !load_word(P+96) && !load_word(P+100) && !load_word(P+108));
    CHECK(g_flag_k == FK_ADD && g_flag_a == W && g_flag_b == SOUND && !g_flag_cf);
    CHECK(load_word(SP-40) == 9 && load_word(SP-44) == P && load_word(SP-48) == 51);
    CHECK(errno == EDOM);
    g_esp += 12;
    g_cur_func = PLAY_PC;
    g_eax = 137;
    g_edx = 3;
}

void REAL(CHANGE)(void) {
    CHECK(!pending && ++stage == 2 && g_esp == SP-60 && g_cur_func == CALLER);
    CHECK(g_ecx == P && g_eax == 137 && g_edx == 3);
    CHECK(!load_word(SP-60) && load_word(SP-56) == 32 && !load_word(SP-52));
    CHECK(load_word(P+CALLBACK) == OLD_PC);
    put_word(P+CALLBACK,NEXT_PC);
    g_esp += 12;
    g_ecx = 73;
    g_cur_func = 135;
}

void REAL(NEXT)(void) {
    CHECK(!pending && ++stage == 3 && g_esp == SP-52 && !load_word(g_esp));
    CHECK(g_ecx == P && g_cur_func == CALLER && load_word(P+CALLBACK) == NEXT_PC);
    put_word(P+ANIMATION,IN);
    put_word(P+FLAGS,0x82);
    put_word(P+FRAME,0);
    if (perturb) put_word(W+ROUNDS,1);
    g_esp += 4;
    g_cur_func = NEXT_PC;
    errno = EAGAIN;
}

#ifdef OM_NATIVE
static recomp_func_t recomp_resolve(uint32_t target) {
    if (target == PLAY_PC) return WRAP(PLAY);
    CHECK(target == NEXT_PC);
    return WRAP(NEXT);
}
#endif

void REAL(ATTACK)(void) {
    ++calls;
    if (!simulate) {
        CHECK(!pending);
        return;
    }
    CHECK(pending && g_ecx == P && g_esp == SP && g_cur_func == OLD_PC);
    put_word(P+FLAGS,2);
    put_word(P+96,0); put_word(P+100,0); put_word(P+108,0);
    put_word(SP-40,9); put_word(SP-44,P); put_word(SP-48,51);
    g_esp = SP-60; g_cur_func = CALLER;
    g_eax = SOUND_TABLE; g_ecx = W+SOUND; g_edx = 0;
    g_flag_k = FK_ADD; g_flag_a = W; g_flag_b = SOUND; g_flag_cf = 0;
    WRAP(PLAY)();
    g_cur_func = CALLER; g_ecx = P; g_esp = SP-60;
    put_word(SP-56,32);
    WRAP(CHANGE)();
    g_cur_func = CALLER; g_ecx = P; g_esp = SP-52;
    WRAP(NEXT)();
    g_esp = SP+4; g_cur_func = CALLER; g_ecx = IN; g_edx = 92; g_eax = 0x84;
    put_word(P+FRAME,92);
    put_word(P+FLAGS,0x84);
    g_flag_a = SP-36; g_flag_b = 36;
}

static void original(unsigned excluded) {
    memcpy(entry,machine,LIMIT);
    dispatch(key);
    CHECK(!memcmp(machine,entry,LIMIT) && errno == EDOM && calls == 1 && !stage);
    CHECK(!handled && !mismatches && other == 1-excluded && delegated == excluded);
}

int main(void) {
    for (unsigned i=0; i<2; ++i) {
        reset();
        simulate = 1;
        perturb = i;
        dispatch(key);
        CHECK(!pending && handled == 1 && !other && !delegated && mismatches == i);
        CHECK(stage == 3 && !load_word(W+ACTIVE) && load_word(W+ROUNDS) == i);
        CHECK(g_eax == 0x84 && load_word(P+FLAGS) == 0x84 && load_word(P+FRAME) == 92);
        CHECK(g_ecx == IN && g_edx == 92 && g_esp == SP+4 && g_cur_func == CALLER);
        CHECK(g_flag_k == FK_ADD && g_flag_a == SP-36 && g_flag_b == 36 && !g_flag_cf);
        CHECK(errno == EAGAIN);
#ifdef OM_NATIVE
        CHECK(!calls && ntrace == 2 && trace[0] == PLAY_PC && trace[1] == NEXT_PC);
#else
        CHECK(calls == 1);
#endif
    }
    reset(); put_word(W+ROUNDS,1); original(0);
    reset(); put_word(W+UNLIMITED,256); original(0);
    reset(); put_word(P+EQUIPPED,0); original(0);
    reset(); put_word(P+FLAGS,4); original(0);
    reset(); put_word(P+FLAGS,2); original(1);
    reset(); ++g_cur_func; original(1);
    reset(); put_word(P+CALLBACK,NEXT_PC); original(1);
    reset(); put_word(P+ANIMATION,P+4); original(1);
    reset(); put_word(P+ANIMATION,UINT32_MAX); original(1);
    reset(); put_word(W+SOUND,0); original(1);
    reset(); put_word(SOUND_TABLE+SOUND_METHOD,0); original(1);
    reset(); ++key; original(1);
    reset(); put_word(SP,1); original(1);
    reset(); g_esp = 8; original(1);
    reset(); g_esp = W+125; original(1);
    return 0;
}
