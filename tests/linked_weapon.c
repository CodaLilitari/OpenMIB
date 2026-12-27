/* Exercise the linked PC routine without launching the game. No effects,
   no input, only an artificial weapon, stack and parent actor offset. */
#include "../tools/guest_buffer.h"
#include <sys/mman.h>
#if defined(OM_EN)
#define REFERENCE sub_0042F930
#define AVAILABLE sub_0042C4B0
#elif defined(OM_IT)
#define REFERENCE sub_0042F920
#define AVAILABLE sub_0042C4A0
#else
#error Select the PC edition
#endif

extern void REFERENCE(void);
extern void AVAILABLE(void);
enum { ACTOR = 1024, TOOL = 8192, SP = 65536, AMMO = 5000, MAXIMUM = 5004, INFINITE = 5012, ACTIVE = 5016 };
static uint8_t expected[68000];
enum { EQUIPPED = 5256 };

static void set32(uint8_t *at, unsigned offset, uint32_t word) {
    memcpy(at+offset, &word, 4);
}

static int check_count(uint8_t *memory, const om_weapon_settings *weapon) {
    set32(memory,ACTOR+EQUIPPED,weapon ? TOOL : 0);
    memcpy(expected,memory,sizeof expected);
    g_esp = SP;
    g_ecx = ACTOR;
    g_eax = 0xcccccccc;
    AVAILABLE();
    return g_esp == SP+4 && g_eax == om_weapon_available(weapon) &&
           !memcmp(memory,expected,sizeof expected);
}

int __wrap_main(void) {
    const uint32_t rounds[] = {0,1,2,8,19,20,21,99,100,0x7fffffff,0x80000000,UINT32_MAX};
    const uint8_t flags[] = {0,1,2,255};
    unsigned total = 0;
    /* build-linux.sh compiles this base directly into guest memory operations.
       The OS can refuse the hint. Never replace an existing mapping. */
    void *base = (void *)(uintptr_t)UINT64_C(0x100000000000);
    uint8_t *memory = mmap(base,sizeof expected,PROT_READ|PROT_WRITE,
                           MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    if (memory != base) {
        fprintf(stderr,"The pinned guest base is unavailable.\n");
        return 2;
    }
    g_mem_base = (ptrdiff_t)(uintptr_t)memory;
    if (!check_count(memory,NULL)) return 1;
    for (size_t i=0; i<sizeof rounds/sizeof *rounds; ++i)
        for (size_t j=0; j<sizeof flags; ++j)
            for (size_t k=0; k<sizeof flags; ++k) {
                unsigned unlimited = flags[j], active = flags[k];
                om_weapon_settings result = {.ammo=rounds[i], .maximum=99,
                    .byte_a=(uint8_t)unlimited, .byte_b=(uint8_t)active};
                memset(memory,0,sizeof expected);
                set32(memory,TOOL+AMMO,result.ammo);
                set32(memory,TOOL+MAXIMUM,result.maximum);
                set32(memory,TOOL+INFINITE,unlimited);
                set32(memory,TOOL+ACTIVE,active);
                if (!check_count(memory,&result)) {
                    fprintf(stderr,"Different actor count for rounds=%" PRIu32 " infinite=%u\n",
                            rounds[i], unlimited);
                    return 1;
                }
                g_esp = SP;
                g_ecx = TOOL;
                g_esi = ACTOR;
                g_eax = 0xcccccccc;
                memcpy(expected,memory,sizeof expected);
                uint32_t accepted = (uint32_t)om_weapon_use(&result);
                set32(expected,TOOL+AMMO,result.ammo);
                set32(expected,TOOL+ACTIVE,result.byte_b);
                REFERENCE();
                /* Ignore the guest routine's stack scratch immediately below SP. */
                if (g_eax != accepted || g_esp != SP+4 || g_esi != ACTOR ||
                    memcmp(memory, expected, SP-32) ||
                    memcmp(memory+SP, expected+SP, sizeof expected-SP)) {
                    fprintf(stderr,"rounds=%" PRIu32 " infinite=%u active=%u "
                            "expected=%" PRIu32 "/%u/%" PRIu32 " got=%" PRIu32 "/%" PRIu32 "/%" PRIu32 "\n",
                            rounds[i], unlimited, active, result.ammo, result.byte_b, accepted,
                            load_word(TOOL+AMMO),load_word(TOOL+ACTIVE),g_eax);
                    return 1;
                }
                ++total;
            }
    munmap(memory,sizeof expected);
    printf("Matched %u isolated weapon uses and %u actor counts\n",total,total+1);
    return 0;
}
