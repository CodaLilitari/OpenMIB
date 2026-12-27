/* Timer mock for schedule.c. The linked-host test uses the real SDK. */
#include <stdint.h>
typedef void (*recomp_func_t)(void);
typedef struct { const char *name; recomp_func_t fn; } win32hle_shim;
extern const win32hle_shim win32hle_winmm[];
extern uint32_t g_eax, args32[5];
#define A32(i) args32[i]
#define RET(value, n) do { g_eax = (value); return; } while (0)
uint32_t hle_call_guest(uint32_t addr, int n, const uint32_t *args);
