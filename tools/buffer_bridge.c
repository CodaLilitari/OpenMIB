/* Optional x86-64 adapter for the pinned reference. Build either a
   shadow comparison or a native substitution, never both. Guest state stays
   out of the portable library. Only linear, non-overlapping copies qualify. */
#include "guest_buffer.h"
#ifdef OM_INVENTORY
extern void om_inventory_finish(const char *mode);
#endif
#ifdef OM_WRITES
extern void om_store_finish(const char *mode);
#endif
#ifdef OM_ACTIONS
extern void om_weapon_finish(const char *mode);
#endif
#ifdef OM_TRIGGERS
extern void om_trigger_finish(const char *mode);
#endif

static _Atomic uint64_t calls, copied, bytes, fallback, mismatches;
extern void __real_sub_004031A0(void);

/* The observed EDX, EAX, ECX and arithmetic flag operands survive this
   boundary. The two scratch words below the entry ESP are visible too. */
typedef struct {
    uint32_t buffer, base, cursor, limit, dest, n, stack;
    uint32_t ebx0, ebp0, esi0, edi0;
} transfer;

static int eligible(const transfer *t) {
    if (t->base > t->cursor || t->cursor > t->limit ||
        t->n > t->limit - t->cursor || t->n > OM_MAX_FILE ||
        t->dest > UINT32_MAX - t->n || (!t->dest && t->n) ||
        !t->base || t->stack < 8 || t->stack > UINT32_MAX - 12) return 0;
    return !overlap(t->cursor, t->n, t->dest, t->n) &&
           !overlap(t->dest, t->n, t->stack - 8, 20) &&
           !overlap(t->dest, t->n, t->buffer, 12) &&
           !overlap(t->cursor, t->n, t->stack - 8, 20) &&
           !overlap(t->cursor, t->n, t->buffer, 12) &&
           !overlap(t->buffer, 12, t->stack - 8, 20);
}

static int matches(const transfer *t, uint32_t next) {
    return g_eax == t->n && g_ecx == next && g_edx == t->buffer &&
           g_esp == t->stack + 12 && g_ebx == t->ebx0 && g_ebp == t->ebp0 &&
           g_esi == t->esi0 && g_edi == t->edi0 &&
           g_cur_func == 0x004031a0u &&
           g_flag_k == FK_ADD && g_flag_a == t->cursor &&
           g_flag_b == t->n && g_flag_cf == 0 &&
           load_word(t->stack - 4) == t->esi0 && load_word(t->stack - 8) == t->edi0 &&
           load_word(t->buffer) == t->base && load_word(t->buffer + 4) == next &&
           load_word(t->buffer + 8) == t->limit;
}

static void delegate(void) {
    ++fallback;
    __real_sub_004031A0();
}

void __wrap_sub_004031A0(void) {
    ++calls;
    int saved = errno;
    if (!g_ecx || g_ecx > UINT32_MAX - 12 || g_esp < 8 || g_esp > UINT32_MAX - 12) {
        delegate();
        return;
    }
    const transfer t = {
        g_ecx, load_word(g_ecx), load_word(g_ecx + 4), load_word(g_ecx + 8),
        load_word(g_esp + 4), load_word(g_esp + 8), g_esp, g_ebx, g_ebp, g_esi, g_edi
    };
    if (!eligible(&t)) {
        delegate();
        return;
    }

    om_stream input = {host(t.base), t.limit - t.base, t.cursor - t.base};
#ifdef OM_SHADOW
    uint8_t *target = malloc(t.n ? t.n : 1);
#else
    uint8_t *target = host(t.dest);
#endif
    if (!target || !om_read_bytes(&input, target, t.n)) {
#ifdef OM_SHADOW
        free(target);
#endif
        errno = saved;
        delegate();
        return;
    }
    uint32_t next = t.base + (uint32_t)input.position;
    ++copied;
    bytes += t.n;
#ifdef OM_SHADOW
    errno = saved;
    __real_sub_004031A0();
    saved = errno;
    int different = !matches(&t, next) || (t.n && memcmp(target, host(t.dest), t.n));
    free(target);
#else
    /* No call to the lifted routine on the native path. Model its boundary
       using the explicit postconditions checked in the shadow build. */
    memcpy(host(t.stack - 4), &t.esi0, 4);
    memcpy(host(t.stack - 8), &t.edi0, 4);
    memcpy(host(t.buffer + 4), &next, 4);
    g_esp = t.stack + 12;
    g_cur_func = 0x004031a0u;
    g_eax = t.n;
    g_ecx = next;
    g_edx = t.buffer;
    g_flag_k = FK_ADD;
    g_flag_a = t.cursor;
    g_flag_b = t.n;
    g_flag_cf = 0;
    int different = !matches(&t, next) || (t.n && memcmp(host(t.cursor), host(t.dest), t.n));
#endif
    if (different && mismatches++ == 0)
        fprintf(stderr, "[openmib-copy] mismatch at call %" PRIu64 "\n", (uint64_t)calls);
    errno = saved;
}

static void finish(void) {
#ifdef OM_SHADOW
    const char *mode = "shadow";
#else
    const char *mode = "native";
#endif
#ifdef OM_INVENTORY
    om_inventory_finish(mode);
#endif
#ifdef OM_WRITES
    om_store_finish(mode);
#endif
#ifdef OM_ACTIONS
    om_weapon_finish(mode);
#endif
#ifdef OM_TRIGGERS
    om_trigger_finish(mode);
#endif
    fprintf(stderr, "[openmib-copy] summary mode=%s calls=%" PRIu64 " copied=%" PRIu64
            " bytes=%" PRIu64 " fallback=%" PRIu64 " mismatches=%" PRIu64 "\n",
            mode, (uint64_t)calls, (uint64_t)copied, (uint64_t)bytes,
            (uint64_t)fallback, (uint64_t)mismatches);
}

#ifdef OM_CAMPAIGN
/* At each paused boundary, supply counts for this process only. No paths,
   guest data, runtime addresses or diagnostics cross the control channel. */
extern void __real_mib_qa_clock(FILE *);
extern void om_campaign_fields(FILE *);
void __wrap_mib_qa_clock(FILE *stream) {
    __real_mib_qa_clock(stream);
    fprintf(stream, ",\"counters\":{\"native\":%u,\"copy_calls\":%" PRIu64
            ",\"copies\":%" PRIu64 ",\"copy_bytes\":%" PRIu64
            ",\"copy_fallback\":%" PRIu64 ",\"copy_mismatch\":%" PRIu64,
#ifdef OM_NATIVE
            1u,
#else
            0u,
#endif
            (uint64_t)calls, (uint64_t)copied, (uint64_t)bytes,
            (uint64_t)fallback, (uint64_t)mismatches);
    om_campaign_fields(stream);
    fputc('}', stream);
}
#endif

/* A successful scripted stop in this host calls _exit directly. Errors and
   signal exits must remain untouched. An absent receipt fails verification. */
extern _Noreturn void __real__exit(int code);
#ifdef OM_TEST_CLOCK
extern int om_clock_finish(void);
#endif
_Noreturn void __wrap__exit(int code) {
    if (code == 0) finish();
#ifdef OM_TEST_CLOCK
    if (code == 0 && !om_clock_finish()) code = 90;
#endif
    __real__exit(code);
}
