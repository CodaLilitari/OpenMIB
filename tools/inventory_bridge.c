/* Optional Linux x86-64 adapter for two measured BinStream field sites.
   The enclosing readers and trace validate receiver, call order, file
   position and the eventual object writes. This boundary covers one
   contiguous field, including the guest state left behind at return. */
#include "guest_buffer.h"

static _Atomic uint64_t icons, weapons, transferred, delegated, different;
static _Atomic uint64_t after_refill;
extern void __real_sub_00411BA0(void);

enum { STREAM_BYTES = 304, SCRATCH = 40, ARG_BYTES = 12 };

typedef struct {
    uint32_t stream, sp, desc, base, cursor, limit, dest, size;
    uint32_t ebx, ebp, esi, edi, scratch[10], args[3];
    uint8_t stream_state[STREAM_BYTES], field[32];
} request;

static int separate(const request *r) {
    const uint32_t regions[][2] = {
        {r->base, r->limit - r->base}, {r->stream, STREAM_BYTES},
        {r->desc, 12}, {r->sp - SCRATCH, SCRATCH + ARG_BYTES}, {r->dest, r->size}
    };
    for (size_t i = 0; i < sizeof regions / sizeof *regions; ++i)
        for (size_t j = 0; j < i; ++j)
            if (overlap(regions[i][0], regions[i][1], regions[j][0], regions[j][1])) return 0;
    return 1;
}

/* The portable reader produces values, including two single-byte fields
   and an unaligned pair of words. Never copy a padded native struct. */
static int decode(request *r, int settings, unsigned slot, size_t filled, const uint8_t *split_name) {
    static const uint8_t icon[] = {4, 17, 21, 25, 29, 33, 37};
    static const uint8_t weapon[] = {0, 4, 8, 12, 13, 14, 18, 22, 54};
    const uint8_t *at = settings ? weapon : icon;
    unsigned count = settings ? 8 : 6;
    if (slot >= count || !r->base || r->cursor < r->base || r->cursor > r->limit ||
        r->limit - r->base > OM_MAX_FILE ||
        r->size != (uint32_t)(at[slot + 1] - at[slot]) ||
        !r->dest || r->dest > UINT32_MAX - r->size || !separate(r)) return 0;
    uint8_t joined[37] = {0};
    const uint8_t *record;
    if (split_name) {
        /* Only the five whole words after a proven name refill qualify.
           The first four bytes are outside all six field transfers. */
        if (settings || !slot) return 0;
        uint32_t consumed = at[slot] - 17;
        if (r->cursor - r->base <= consumed) return 0;
        uint32_t suffix = r->cursor - r->base - consumed;
        if (suffix >= 13 || filled < suffix + 20 || r->limit - r->base < suffix + 20 ||
            memcmp(host(r->base), split_name + 13 - suffix, suffix)) return 0;
        memcpy(joined + 4, split_name, 13);
        memcpy(joined + 17, host(r->base + suffix), 20);
        record = joined;
    } else {
        if (r->cursor - r->base < at[slot]) return 0;
        uint32_t start = r->cursor - at[slot];
        if (r->limit - start < at[count] || filled < start - r->base + at[count]) return 0;
        record = host(start);
    }
    if (settings) {
        om_weapon_settings v;
        if (om_read_weapon_settings(record, at[count], 0, &v)) return 0;
        const void *fields[] = {&v.ammo, &v.maximum, &v.kickback_bits, &v.byte_a,
                                &v.byte_b, &v.variation, &v.field18, v.effect};
        memcpy(r->field, fields[slot], r->size);
    } else {
        om_icon v;
        if (om_read_icon(record, at[count], 0, &v)) return 0;
        const void *fields[] = {v.name, &v.width, &v.height, &v.flag, &v.x, &v.y};
        memcpy(r->field, fields[slot], r->size);
    }
    return 1;
}

static int prepare_request(request *r, int settings, unsigned slot, size_t filled,
                           const uint8_t *split_name) {
    if (!g_ecx || g_ecx > UINT32_MAX - STREAM_BYTES || g_esp < SCRATCH ||
        g_esp > UINT32_MAX - ARG_BYTES || g_flag_cf || !filled) return 0;
    uint32_t desc = load_word(g_ecx + 0x12c);
    if (!desc || desc != g_edx || desc > UINT32_MAX - 12) return 0;
    *r = (request){
        .stream = g_ecx, .sp = g_esp, .desc = desc, .base = load_word(desc),
        .cursor = load_word(desc + 4), .limit = load_word(desc + 8),
        .dest = load_word(g_esp + 4), .size = load_word(g_esp + 8),
        .ebx = g_ebx, .ebp = g_ebp, .esi = g_esi, .edi = g_edi
    };
    if (!decode(r, settings, slot, filled, split_name)) return 0;
    const uint32_t scratch[] = {
        r->stream, r->size, 0, r->dest, r->size, r->ebp, r->edi, r->esi, r->ebx, r->limit
    };
    memcpy(r->scratch, scratch, SCRATCH);
    memcpy(r->stream_state, host(r->stream), STREAM_BYTES);
    memcpy(r->args, host(r->sp), ARG_BYTES);
    return 1;
}

static int matches_field(const request *r, uint32_t next) {
    return g_eax == 1 && g_ecx == next && g_edx == r->desc && g_esp == r->sp + ARG_BYTES &&
           g_ebx == r->ebx && g_ebp == r->ebp && g_esi == r->esi && g_edi == r->edi &&
           g_cur_func == 0x00411ba0u && g_flag_k == FK_ADD && g_flag_a == r->sp - 4 &&
           g_flag_b == 4 && !g_flag_cf && load_word(r->desc) == r->base &&
           load_word(r->desc + 4) == next && load_word(r->desc + 8) == r->limit &&
           !memcmp(r->stream_state, host(r->stream), STREAM_BYTES) &&
           !memcmp(r->args, host(r->sp), ARG_BYTES) &&
           !memcmp(r->scratch, host(r->sp - SCRATCH), SCRATCH) &&
           !memcmp(r->field, host(r->dest), r->size) &&
           !memcmp(r->field, host(r->cursor), r->size);
}

void om_inventory_field(int settings, unsigned slot, size_t filled, const uint8_t *split_name) {
    int saved = errno;
    request r;
    if (!prepare_request(&r, settings, slot, filled, split_name)) {
        ++delegated;
        errno = saved;
        __real_sub_00411BA0();
        return;
    }
    uint32_t next = r.cursor + r.size;
    if (settings) ++weapons;
    else ++icons;
    if (split_name) ++after_refill;
    transferred += r.size;
#ifdef OM_SHADOW
    errno = saved;
    __real_sub_00411BA0();
    saved = errno;
#else
    /* The replacement bypasses both reference calls. The outer routine
       leaves ten scratch words, an advanced descriptor and ADD state. */
    memcpy(host(r.dest), r.field, r.size);
    memcpy(host(r.sp - SCRATCH), r.scratch, SCRATCH);
    memcpy(host(r.desc + 4), &next, sizeof next);
    g_eax = 1;
    g_ecx = next;
    g_esp = r.sp + ARG_BYTES;
    g_cur_func = 0x00411ba0u;
    g_flag_k = FK_ADD;
    g_flag_a = r.sp - 4;
    g_flag_b = 4;
    g_flag_cf = 0;
#endif
    if (!matches_field(&r, next) && different++ == 0)
        fprintf(stderr, "[openmib-fields] mismatch at %s slot %u\n", settings ? "Weapon" : "Sprite2D", slot);
    errno = saved;
}

void om_inventory_finish(const char *mode) {
    fprintf(stderr, "[openmib-fields] summary mode=%s icons=%" PRIu64 " weapons=%" PRIu64
            " bytes=%" PRIu64 " fallback=%" PRIu64 " mismatches=%" PRIu64 "\n", mode,
            (uint64_t)icons, (uint64_t)weapons, (uint64_t)transferred,
            (uint64_t)delegated, (uint64_t)different);
}

#ifdef OM_CAMPAIGN
void om_campaign_fields(FILE *stream) {
    fprintf(stream, ",\"after_refill\":%" PRIu64, (uint64_t)after_refill);
    fprintf(stream, ",\"icons\":%" PRIu64 ",\"weapons\":%" PRIu64
            ",\"field_bytes\":%" PRIu64 ",\"field_fallback\":%" PRIu64
            ",\"field_mismatch\":%" PRIu64, (uint64_t)icons, (uint64_t)weapons,
            (uint64_t)transferred, (uint64_t)delegated, (uint64_t)different);
}
#endif
