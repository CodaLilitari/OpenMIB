/* No toolkit or game data. Deliberately unaligned guest regions. */
#include "../tools/weapon_store.c"
#define CHECK(x) do { if (!(x)) { fprintf(stderr,"line %d: %s\n",__LINE__,#x); abort(); } } while (0)

enum { FILE_OBJ = 103, DESC = 427, OWNER = 603, SP = 7001, BASE = 11053, END = BASE+133120 };
static uint8_t machine[END+16], expected[END+16];
static int invoked, accept, disturb;
static const unsigned member[] = {5000,5004,5008,5012,5016,5020,5028,5040};
static const unsigned width[] = {4,4,4,1,1,4,4,32};

static void put(uint8_t *dst, unsigned at, uint32_t value) {
    memcpy(dst+at,&value,4);
}

static void setup(uint32_t cursor) {
    memset(machine,0x84,sizeof machine);
    g_mem_base = (ptrdiff_t)(uintptr_t)machine;
    put(machine,FILE_OBJ+12,0);
    put(machine,FILE_OBJ+300,DESC);
    put(machine,DESC,BASE);
    put(machine,DESC+4,cursor);
    put(machine,DESC+8,END);
    put(machine,OWNER,WEAPON);
    for (unsigned i = 0; i < 72; ++i) machine[OWNER+5000+i] = (uint8_t)(23*i+1);
    invoked = disturb = accept = 0;
    records = writes = delegated = mismatches = 0;
    pending = (sequence){0};
}

static void issue(unsigned i) {
    g_esp = SP; g_ecx = g_esi = FILE_OBJ; g_edi = OWNER;
    g_eax = 15; g_ebp = 96; g_ebx = WEAPON; g_edx = 17;
    g_flag_a = 6; g_flag_b = 7; g_flag_k = FK_TEST; g_flag_cf = 1;
    g_cur_func = STORE;
    uint32_t src = OWNER+member[i];
    if (width[i] == 1) {
        machine[SP+27] = machine[src];
        src = SP+27;
    }
    put(machine,SP,0);
    put(machine,SP+4,src);
    put(machine,SP+8,width[i]);
    errno = EAGAIN;
}

/* Build the expected memory directly from the call arguments. */
static void predict(unsigned i) {
    uint32_t pos = load_word(DESC+4), next = pos+width[i];
    memcpy(expected,machine,sizeof expected);
    memcpy(expected+pos,machine+OWNER+member[i],width[i]);
    put(expected,DESC+4,next);
    const uint32_t words[] = {FILE_OBJ,WEAPON,FILE_OBJ,OWNER,96,next,0};
    for (unsigned j = 0; j < 7; ++j) put(expected,SP-4*(j+1),words[j]);
    accept = 1;
}

void __real_sub_00411CD0(void) {
    ++invoked;
    if (!accept) return;
    memcpy(machine,expected,sizeof expected);
    g_eax = 1; g_edx = g_ecx = DESC; g_esp = SP+12; g_cur_func = 0x411cd0;
    g_flag_k = FK_ADD; g_flag_a = SP-4; g_flag_b = 4; g_flag_cf = 0;
    if (disturb == 1) ++g_edx;
    if (disturb == 2) ++machine[SP-24];
    if (disturb == 3) ++machine[load_word(DESC+4)-1];
    if (disturb == 4) ++machine[FILE_OBJ+3];
    if (disturb == 5) ++g_flag_b;
    if (disturb == 6) ++machine[DESC+4];
    if (disturb == 7) ++machine[OWNER+5000];
    if (disturb) errno = EDOM;
}

static void compare(uint32_t cursor) {
    setup(cursor);
    for (unsigned i = 0; i < 8; ++i) {
        issue(i);
        predict(i);
        __wrap_sub_00411CD0();
        CHECK(!mismatches && !delegated && errno == EAGAIN);
        CHECK(!memcmp(machine,expected,sizeof expected));
        CHECK(g_esp == SP+12 && g_ecx == DESC && g_edx == DESC && g_eax == 1);
        CHECK(g_esi == FILE_OBJ && g_edi == OWNER && g_ebx == WEAPON && g_ebp == 96);
        CHECK(g_flag_a == SP-4 && g_flag_b == 4 && !g_flag_cf && g_flag_k == FK_ADD);
    }
    CHECK(writes == 8 && records == 1 && !pending.index && load_word(DESC+4) == cursor+54);
#ifdef OM_SHADOW
    CHECK(invoked == 8);
#else
    CHECK(!invoked);
#endif
}

static void fallback(unsigned reason) {
    setup(BASE+151);
    issue(0);
    switch (reason) {
    case 0: g_cur_func = 0; break;
    case 1: g_edi = UINT32_MAX-10; break;
    case 2: g_ebx = 3; break;
    case 3: put(machine,OWNER,1); break;
    case 4: g_esi = 0; break;
    case 5: put(machine,FILE_OBJ+12,1); break;
    case 6: put(machine,FILE_OBJ+300,0); break;
    case 7: put(machine,DESC,UINT32_MAX-4); break;
    case 8: put(machine,DESC+4,BASE-1); break;
    case 9: put(machine,DESC+4,END-53); break;
    case 10: put(machine,DESC+8,END-1); break;
    case 11: put(machine,SP,3); break;
    case 12: g_esp = 16; break;
    case 13: put(machine,SP+4,OWNER+5004); break;
    case 14: put(machine,SP+8,5); break;
    case 15:
        put(machine,DESC,OWNER); put(machine,DESC+8,OWNER+133120);
        break;
    case 16: case 17: case 18: case 19:
        for (unsigned i = 0; i < 3; ++i) {
            issue(i); predict(i); __wrap_sub_00411CD0();
        }
        CHECK(writes == 3 && pending.index == 3);
        invoked = accept = 0;
        issue(3);
        if (reason == 16) ++machine[SP+27];
        if (reason == 17) ++machine[BASE+151];
        if (reason == 18) ++machine[DESC+4];
        if (reason == 19) put(machine,SP+4,OWNER+5012);
        break;
    }
    memcpy(expected,machine,sizeof expected);
    __wrap_sub_00411CD0();
    CHECK(invoked == 1 && delegated == (reason != 0) && !mismatches && !records);
    CHECK(!pending.index && !memcmp(expected,machine,sizeof machine) && errno == EAGAIN);
}

int main(void) {
    compare(BASE);
    compare(BASE+65535);
    compare(END-54);
    for (unsigned n = 0; n < 20; ++n) fallback(n);
#ifdef OM_SHADOW
    for (int i = 1; i <= 7; ++i) {
        setup(BASE+137);
        issue(0); predict(0);
        disturb = i;
        __wrap_sub_00411CD0();
        CHECK(errno == EDOM && mismatches == 1);
    }
#endif
    return 0;
}
