/* Opt-in Linux comparison only. Substitute the eight measured settings
   writes when the complete block fits in the game's existing save buffer.
   All other bytes, flushes and file operations remain with the reference. */
#include "guest_buffer.h"
#if defined(OM_EN)
enum { STORE = 0x0042fc70, WEAPON = 0x004532d0 };
#elif defined(OM_IT)
enum { STORE = 0x0042fc60, WEAPON = 0x004542b8 };
#else
#error Select the PC edition
#endif

enum { CAPACITY = 130 * 1024, BLOCK = 54, STREAM = 304, SCRATCH = 28, FRAME = 28 };
static const unsigned field[] = {0,4,8,12,13,14,18,22,BLOCK};
static const unsigned origin[] = {5000,5004,5008,0,0,5020,5028,5040};
extern void __real_sub_00411CD0(void);
static _Atomic uint64_t records, writes, delegated, mismatches;

typedef struct {
    uint32_t owner, sp, stream, desc, base, start;
    unsigned index;
    uint8_t bytes[BLOCK];
} sequence;
static _Thread_local sequence pending;

typedef struct {
    uint32_t cursor, size, next, argument, ebp, scratch[7];
    uint8_t stream[STREAM], stack[FRAME];
} transfer;

static int valid(uint32_t address, uint32_t bytes) {
    return address && address <= UINT32_MAX-bytes;
}

static int disjoint(uint32_t desc, uint32_t base) {
    const uint32_t areas[][2] = {
        {g_ecx,STREAM}, {g_edi,5072}, {desc,12}, {base,CAPACITY}, {g_esp-SCRATCH,SCRATCH+FRAME}
    };
    for (size_t i = 0; i < sizeof areas / sizeof *areas; ++i)
        for (size_t j = 0; j < i; ++j)
            if (overlap(areas[i][0],areas[i][1],areas[j][0],areas[j][1])) return 0;
    return 1;
}

/* Runtime byte fields are words. The PC save path stages their low bytes
   at SP+27. Keep the portable writer independent of guest object layout. */
static int encode(uint32_t owner, uint8_t *bytes) {
    om_weapon_settings settings = {
        .ammo = load_word(owner+5000), .maximum = load_word(owner+5004),
        .kickback_bits = load_word(owner+5008), .byte_a = (uint8_t)load_word(owner+5012),
        .byte_b = (uint8_t)load_word(owner+5016), .variation = load_word(owner+5020),
        .field18 = load_word(owner+5028)
    };
    memcpy(settings.effect,host(owner+5040),sizeof settings.effect);
    return !om_write_weapon_settings(bytes,BLOCK,0,&settings);
}

static int prepare(transfer *t, sequence *s) {
    if (g_ebx != WEAPON || g_esi != g_ecx || !valid(g_edi,5072) ||
        !valid(g_ecx,STREAM) || g_esp <= SCRATCH || !valid(g_esp,FRAME) ||
        load_word(g_edi) != WEAPON || load_word(g_ecx+12) || load_word(g_esp)) return 0;
    uint32_t desc = load_word(g_ecx+300);
    if (!valid(desc,12)) return 0;
    uint32_t base = load_word(desc), cursor = load_word(desc+4);
    if (!valid(base,CAPACITY) || load_word(desc+8) != base+CAPACITY || cursor < base ||
        !disjoint(desc,base)) return 0;
    unsigned i = s->index;
    uint32_t argument = origin[i] ? g_edi+origin[i] : g_esp+27;
    uint32_t size = field[i+1]-field[i];
    if (load_word(g_esp+4) != argument || load_word(g_esp+8) != size) return 0;
    if (!i) {
        if (cursor > base+CAPACITY-BLOCK) return 0;
        *s = (sequence){.owner=g_edi, .stream=g_ecx, .sp=g_esp, .base=base,
                        .desc=desc, .start=cursor};
        if (!encode(s->owner,s->bytes)) return 0;
    }
    if (s->owner != g_edi || s->stream != g_ecx || s->sp != g_esp ||
        s->base != base || s->desc != desc || cursor != s->start+field[i] ||
        memcmp(s->bytes,host(s->start),field[i]) ||
        memcmp(s->bytes+field[i],host(argument),size)) return 0;

    *t = (transfer){ .cursor=cursor, .size=size, .next=cursor+size, .argument=argument,
        .ebp=g_ebp, .scratch={0,cursor+size,g_ebp,g_edi,g_esi,g_ebx,g_ecx} };
    memcpy(t->stream,host(g_ecx),STREAM);
    memcpy(t->stack,host(g_esp),FRAME);
    return 1;
}

static int agrees(const transfer *t, const sequence *s) {
    unsigned pos = field[s->index];
    return g_cur_func == 0x411cd0 && g_eax == 1 && g_ecx == s->desc && g_edx == s->desc &&
           g_esp == s->sp+12 && g_ebp == t->ebp && g_edi == s->owner && g_esi == s->stream &&
           g_ebx == WEAPON && g_flag_k == FK_ADD && g_flag_a == s->sp-4 && g_flag_b == 4 &&
           !g_flag_cf && load_word(s->desc) == s->base && load_word(s->desc+4) == t->next &&
           load_word(s->desc+8) == s->base+CAPACITY &&
           !memcmp(host(s->stream),t->stream,STREAM) && !memcmp(host(s->sp),t->stack,FRAME) &&
           !memcmp(host(s->sp-SCRATCH),t->scratch,SCRATCH) &&
           !memcmp(host(t->argument),s->bytes+pos,t->size) &&
           !memcmp(host(s->start),s->bytes,pos+t->size);
}

static void report(const sequence *s) {
    uint64_t digest = UINT64_C(14695981039346656037);
    for (unsigned i = 0; i < BLOCK; ++i)
        digest = (digest ^ host(s->start)[i]) * UINT64_C(1099511628211);
    fprintf(stderr,"[openmib-store] offset=%" PRIu32 " ammo=%" PRIu32 " bytes=%016" PRIx64 "\n",
            s->start-s->base, load_word(s->start),digest);
}

void __wrap_sub_00411CD0(void) {
    if (g_cur_func != STORE) {
        __real_sub_00411CD0();
        return;
    }
    int saved = errno;
    transfer t;
    sequence *s = &pending;
    if (!prepare(&t,s)) {
        s->index = 0;
        ++delegated;
        errno = saved;
        __real_sub_00411CD0();
        return;
    }
    ++writes;
#ifdef OM_SHADOW
    errno = saved;
    __real_sub_00411CD0();
    saved = errno;
#else
    memcpy(host(t.cursor),s->bytes+field[s->index],t.size);
    memcpy(host(s->desc+4),&t.next,4);
    memcpy(host(s->sp-SCRATCH),t.scratch,SCRATCH);
    g_eax = 1;
    g_ecx = g_edx = s->desc;
    g_esp = s->sp+12;
    g_cur_func = 0x411cd0;
    g_flag_k = FK_ADD;
    g_flag_a = s->sp-4;
    g_flag_b = 4;
    g_flag_cf = 0;
#endif
    if (!agrees(&t,s)) ++mismatches;
    if (++s->index == 8) {
        ++records;
        report(s);
        s->index = 0;
    }
    errno = saved;
}

void om_store_finish(const char *mode) {
    fprintf(stderr,"[openmib-store] summary mode=%s records=%" PRIu64 " fields=%" PRIu64
            " fallback=%" PRIu64 " mismatches=%" PRIu64 "\n",mode,
            (uint64_t)records,(uint64_t)writes,(uint64_t)delegated,(uint64_t)mismatches);
}
