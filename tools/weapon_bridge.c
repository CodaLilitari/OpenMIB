/* Optional PC weapon-use boundary. The caller selects the actor, weapon
   and firing time. Keep RenderWare and both effect helpers in the host. */
#include "weapon_guest.h"

static _Atomic uint64_t handled, delegated, mismatches;

typedef struct {
    uint32_t weapon, sp, actor, saved_b, saved_p, saved_d;
    uint32_t parent, child, effect, before;
    om_weapon_settings next;
    uint64_t fingerprint;
    unsigned order;
} activation;

static _Thread_local activation *in_use;
extern void REAL(USE)(void);
#ifdef OM_TEST_CLOCK
extern uint64_t om_clock_ticks(void);
#endif

static int prepare(activation *a, uint64_t effect_key) {
    const uint32_t w = g_ecx, player = g_esi;
    if (in_use || g_cur_func != CALLER || g_esp < 20 ||
        !span(g_esp,4) || load_word(g_esp) != 0 ||
        !span(player,EQUIPPED+4) || !span(w,EFFECT_NAME+32) ||
        load_word(player) != PLAYER || load_word(w) != WEAPON ||
        load_word(player+EQUIPPED) != w) return 0;

    /* Restrict live use to the measured, finite pistol settings. A label
       alone is ambiguous between the standalone and common declarations. */
    uint32_t ammo = load_word(w+ROUNDS);
    if (!ammo || ammo > 20 || !pistol_settings(w,effect_key))
        return 0;

    const uint32_t parent = load_word(w+PARENT), child = load_word(w+CHILD), effect = load_word(w+FX);
    if (!span(parent,CLUMP+4) || !span(child,CLUMP+4) || !span(effect,EFFECT_FLAGS+4)) return 0;
    const uint32_t p = load_word(parent+CLUMP), c = load_word(child+CLUMP);
    const uint32_t areas[][2] = {
        {w,EFFECT_NAME+32}, {player,EQUIPPED+4}, {g_esp-20,24}, {effect,EFFECT_FLAGS+4},
        {parent,CLUMP+4}, {child,CLUMP+4}, {p,4}, {c,4}
    };
    if (!separate(areas,sizeof areas/sizeof *areas) || !load_word(p) || !load_word(c)) return 0;
    *a = (activation){ .weapon = w, .actor = player, .sp = g_esp, .saved_b = g_ebx,
        .saved_p = g_ebp, .saved_d = g_edi, .parent = p, .child = c, .effect = effect,
        .before = ammo, .fingerprint = UINT64_C(14695981039346656037),
        .next = { .ammo = ammo, .maximum = 99, .variation = 2, .field18 = 3 } };
    return om_weapon_use(&a->next);
}

/* Compare the registers, lazy flags, scratch and arguments at each nested
   boundary. Only the fingerprint is written to the local test log. */
static void sample(activation *a) {
    uint32_t state[] = {g_eax, g_ecx, g_edx, g_ebx, g_esp, g_ebp, g_esi, g_edi,
        g_cur_func, g_flag_k, g_flag_a, g_flag_b, g_flag_cf, load_word(a->weapon+ROUNDS),
        load_word(a->weapon+ACTIVE), load_word(a->effect+EFFECT_FLAGS)};
    a->fingerprint = append(a->fingerprint,state,sizeof state);
    a->fingerprint = append(a->fingerprint,host(a->sp-20),24);
}

static void observe(unsigned stage, void (*call)(void)) {
    activation *a = in_use;
    if (!a) {
        call();
        return;
    }
    a->order = 10*a->order + stage;
    sample(a);
    in_use = NULL;
    call();
    in_use = a;
    sample(a);
}

#define HOOK(name,stage) \
    extern void REAL(name)(void); \
    void WRAP(name)(void) { observe(stage,REAL(name)); }

HOOK(ATTACH,1)
HOOK(START_FX,2)
HOOK(SHOW_FX,3)

#ifdef OM_NATIVE
static void test_value(uint32_t value) {
    g_flag_k = FK_TEST;
    g_flag_a = g_flag_b = value;
    g_flag_cf = 0;
}

/* Two or three stack arguments, with the zero return word used by the
   pinned runtime. The callee pops its arguments and supplies the flags. */
static void invoke(const activation *a, void (*callback)(void), const uint32_t *args, unsigned n) {
    g_cur_func = USE_PC;
    g_esp = a->sp - 8 - 4*n;
    put_word(g_esp,0);
    memcpy(host(g_esp+4),args,4*n);
    callback();
}

static void activate(const activation *a) {
    uint32_t w = a->weapon;
    put_word(a->sp-4,a->actor);
    g_esi = w;
    put_word(w+ROUNDS,a->next.ammo);
    put_word(w+ACTIVE,a->next.byte_b);

    /* The host owns the clumps and the effect lifetime. */
    g_ecx = a->parent;
    g_eax = load_word(a->parent);
    g_edx = load_word(a->child);
    test_value(a->effect);
    invoke(a,WRAP(ATTACH),(uint32_t[]){g_eax,g_edx},2);
    test_value(g_eax);
    if (g_eax) {
        g_ecx = load_word(w+FX);
        invoke(a,WRAP(START_FX),(uint32_t[]){0,1,1},3);
    }
    g_eax = load_word(w+FX);
    test_value(g_eax);
    if (g_eax) {
        uint32_t flags = load_word(g_eax+EFFECT_FLAGS) | 1u;
        put_word(g_eax+EFFECT_FLAGS,flags);
        test_value(flags);
        g_ecx = g_eax;
        invoke(a,WRAP(SHOW_FX),(uint32_t[]){0,0,1},3);
    }
    g_cur_func = USE_PC;
    g_eax = 1;
    g_esi = a->actor;
    g_esp += 8; /* saved actor and outer return */
}
#endif

static void dispatch(uint64_t effect_key) {
    activation a;
    int saved = errno;
    if (!prepare(&a,effect_key)) {
        ++delegated;
        errno = saved;
        REAL(USE)();
        return;
    }
    ++handled;
    in_use = &a;
    errno = saved;
#ifdef OM_SHADOW
    REAL(USE)();
#else
    activate(&a);
#endif
    saved = errno;
    in_use = NULL;
    sample(&a);
    const uint32_t after = load_word(a.weapon+ROUNDS);
    if (g_eax != 1 || after != a.next.ammo || load_word(a.weapon+ACTIVE) != a.next.byte_b ||
        g_cur_func != USE_PC || g_esp != a.sp+4 || g_esi != a.actor || g_edi != a.saved_d ||
        g_ebx != a.saved_b || g_ebp != a.saved_p || load_word(a.sp-4) != a.actor ||
        load_word(a.sp) != 0) ++mismatches;
#ifdef OM_TEST_CLOCK
    fprintf(stderr, "[openmib-use] tick=%" PRIu64 " before=%" PRIu32 " after=%" PRIu32
            " effects=%u state=%016" PRIx64 "\n",
            om_clock_ticks(),a.before,after,a.order,a.fingerprint);
#endif
    errno = saved;
}

void WRAP(USE)(void) {
    dispatch(PISTOL_KEY);
}

void om_weapon_finish(const char *mode) {
    fprintf(stderr, "[openmib-use] summary mode=%s handled=%" PRIu64
        " fallback=%" PRIu64 " mismatches=%" PRIu64 "\n",mode,
        (uint64_t)handled,(uint64_t)delegated,(uint64_t)mismatches);
}
