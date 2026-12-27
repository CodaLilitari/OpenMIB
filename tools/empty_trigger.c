/* Empty equipped pistol only, on the synchronized Linux link. The translated
   sound, state change and newly selected action still run in the guest. */
#include "weapon_guest.h"
#ifdef OM_EN
#define ATTACK sub_0042CF50
#define CHANGE sub_0043A8D0
enum { SOUND_TABLE = 0x4530b0 };
#else
#define ATTACK sub_0042CF40
#define CHANGE sub_0043A8C0
enum { SOUND_TABLE = 0x4540b0 };
#endif
#define PLAY sub_00402870
#define NEXT sub_0040FCC0
enum {
    FLAGS = 88, FRAME = 168, ANIMATION = 4752, CALLBACK = 4780, INDEX = 132,
    SOUND = 5172, SOUND_NAME = 60, SOUND_METHOD = 16, OLD_PC = 0x40fbd0, NEXT_PC = 0x40fcc0,
    PLAY_PC = 0x402870, SCRATCH = 60
};

typedef struct {
    uint32_t actor, weapon, sp, b, d, bp, order;
    uint64_t fingerprint, sound;
} trigger;

static _Thread_local trigger *pending;
static _Atomic uint64_t handled, other, delegated, mismatches;
extern void REAL(ATTACK)(void);
#ifdef OM_TEST_CLOCK
extern uint64_t om_clock_ticks(void);
#endif

/* Leave unrelated attacks to the original. Count empty attempts excluded
   by a guard separately so the comparison cannot mistake them for coverage. */
static int prepare(trigger *t, uint64_t key) {
    const uint32_t p = g_ecx;
    if (pending || !span(p,EQUIPPED+4) || load_word(p) != PLAYER ||
        !(load_word(p+FLAGS) & 2u)) return 0;
    const uint32_t w = load_word(p+EQUIPPED);
    if (!span(w,SOUND+SOUND_NAME+13)) return 0;
    om_weapon_settings current = {
        .ammo = load_word(w+ROUNDS), .maximum = load_word(w+MAXIMUM),
        .byte_a = load_word(w+UNLIMITED) != 0
    };
    if (!om_empty_trigger(&current,load_word(p+FLAGS))) return 0;
    const uint32_t regions[][2] = {
        {p,EQUIPPED+4}, {w,SOUND+SOUND_NAME+13}, {load_word(p+ANIMATION),INDEX+4},
        {g_esp-SCRATCH,SCRATCH+4}, {SOUND_TABLE,SOUND_METHOD+4}
    };
    if (g_cur_func != OLD_PC || g_esi != p || g_esp < SCRATCH ||
        !separate(regions,sizeof regions/sizeof *regions) || load_word(g_esp) ||
        load_word(p+FLAGS) != 6 || load_word(p+CALLBACK) != OLD_PC ||
        load_word(w) != WEAPON || !pistol_settings(w,key) || load_word(w+SOUND) != SOUND_TABLE ||
        load_word(SOUND_TABLE+SOUND_METHOD) != PLAY_PC) return -1;
    *t = (trigger){ .actor=p, .weapon=w, .sp=g_esp, .b=g_ebx, .d=g_edi, .bp=g_ebp,
        .fingerprint=UINT64_C(14695981039346656037) };
    return 1;
}

static void sample(trigger *t) {
    uint32_t p = t->actor, w = t->weapon;
    const uint32_t data[] = {
        g_eax,g_ecx,g_edx,g_ebx,g_esp,g_ebp,g_esi,g_edi,g_cur_func,
        g_flag_k,g_flag_a,g_flag_b,g_flag_cf,load_word(p+FLAGS),load_word(p+96),
        load_word(p+100),load_word(p+108),load_word(p+FRAME),load_word(p+CALLBACK),
        load_word(p+ANIMATION),load_word(p+EQUIPPED),load_word(w+ROUNDS),
        load_word(w+ACTIVE),load_word(w+SOUND)
    };
    t->fingerprint = append(t->fingerprint,data,sizeof data);
    t->fingerprint = append(t->fingerprint,host(t->sp-SCRATCH),SCRATCH+4);
}

static void observe(unsigned stage, void (*call)(void)) {
    trigger *t = pending;
    if (!t) {
        call();
        return;
    }
    if (stage == 1) {
        if (g_ecx != t->weapon+SOUND || g_eax != SOUND_TABLE) ++mismatches;
        else t->sound = append(UINT64_C(14695981039346656037),host(g_ecx+SOUND_NAME),13);
    }
    t->order = 10*t->order + stage;
    sample(t);
    pending = NULL;
    call();
    pending = t;
    sample(t);
}

#define HOOK(name,stage) \
    extern void REAL(name)(void); \
    void WRAP(name)(void) { observe(stage,REAL(name)); }
HOOK(PLAY,1)
HOOK(CHANGE,2)
HOOK(NEXT,3)

#ifdef OM_NATIVE
static void add_flags(uint32_t a, uint32_t b) {
    g_flag_k = FK_ADD;
    g_flag_a = a;
    g_flag_b = b;
    g_flag_cf = 0;
}

/* Use the reference resolver and trace ring for both indirect calls.
   The pinned guest uses a zero return word and callee-cleaned arguments. */
static void indirect(uint32_t target) {
    g_cur_func = CALLER;
    RECOMP_ICALL_TRACE(target);
    recomp_func_t fn = recomp_resolve(target);
    if (!fn) {
        ++mismatches;
        g_eax = 0;
        return;
    }
    g_esp -= 4;
    put_word(g_esp,0);
    fn();
}

static void respond(const trigger *t) {
    const uint32_t p = t->actor, sp = t->sp;
    put_word(sp-40,t->b);
    put_word(sp-44,p);
    put_word(sp-48,t->d);
    put_word(p+FLAGS,load_word(p+FLAGS) & ~4u);
    put_word(p+96,0);
    put_word(p+100,0);
    put_word(p+108,0);

    g_edx = 0;
    g_ecx = t->weapon+SOUND;
    g_eax = load_word(g_ecx);
    add_flags(t->weapon,SOUND);
    g_esp = sp-56;
    put_word(sp-56,0);
    put_word(sp-52,0);
    indirect(load_word(g_eax+SOUND_METHOD));

    g_ecx = p;
    g_cur_func = CALLER;
    g_esp = sp-60;
    put_word(sp-60,0);
    put_word(sp-56,32);
    put_word(sp-52,0);
    WRAP(CHANGE)();

    /* The change selects a new callback. Both it and the animation
       pointer must be read after the guest that can change them. */
    g_ecx = p;
    indirect(load_word(p+CALLBACK));
    g_cur_func = CALLER;
    g_ecx = load_word(p+ANIMATION);
    g_edx = load_word(g_ecx+INDEX);
    put_word(p+FRAME,g_edx);
    g_eax = (load_word(p+FLAGS) & ~2u) | 4u;
    put_word(p+FLAGS,g_eax);
    g_edi = load_word(sp-48);
    g_esi = load_word(sp-44);
    g_ebx = load_word(sp-40);
    add_flags(sp-36,36);
    g_esp = sp+4;
}
#endif

static void dispatch(uint64_t key) {
    trigger t;
    int saved = errno;
    int decision = prepare(&t,key);
    if (decision <= 0) {
        if (decision < 0) ++delegated;
        else ++other;
        errno = saved;
        REAL(ATTACK)();
        return;
    }
    ++handled;
    pending = &t;
    errno = saved;
#ifdef OM_SHADOW
    REAL(ATTACK)();
#else
    respond(&t);
#endif
    saved = errno;
    pending = NULL;
    sample(&t);
    const uint32_t p = t.actor, anim = load_word(p+ANIMATION);
    if (t.order != 123 || g_cur_func != CALLER || g_esp != t.sp+4 || load_word(t.sp) ||
        g_ebx != t.b || g_edi != t.d || g_esi != p || g_ebp != t.bp ||
        g_ecx != anim || !span(anim,INDEX+4) || g_edx != load_word(anim+INDEX) ||
        g_edx != load_word(p+FRAME) || g_eax != load_word(p+FLAGS) || (g_eax & 6u) != 4 ||
        load_word(p+CALLBACK) != NEXT_PC || load_word(p+EQUIPPED) != t.weapon ||
        load_word(t.weapon+ROUNDS) || load_word(t.weapon+ACTIVE)) ++mismatches;
#ifdef OM_TEST_CLOCK
    fprintf(stderr, "[openmib-empty] tick=%" PRIu64 " stages=%u flags=%" PRIu32
            " frame=%" PRIu32 " sound=%016" PRIx64 " state=%016" PRIx64 "\n",
            om_clock_ticks(),t.order,g_eax,g_edx,t.sound,t.fingerprint);
#endif
    errno = saved;
}

void WRAP(ATTACK)(void) {
    dispatch(PISTOL_KEY);
}

void om_trigger_finish(const char *mode) {
    fprintf(stderr, "[openmib-empty] summary mode=%s handled=%" PRIu64 " other=%" PRIu64
            " fallback=%" PRIu64 " mismatches=%" PRIu64 "\n",mode,
            (uint64_t)handled,(uint64_t)other,(uint64_t)delegated,(uint64_t)mismatches);
}
