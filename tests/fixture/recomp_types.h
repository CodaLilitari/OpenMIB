/* Test double for the adapter. No toolkit, executable or lift required. */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { FK_ADD = 17, FK_TEST = 3 };
static ptrdiff_t g_mem_base;
static uint32_t g_eax, g_ebx, g_ecx, g_edx, g_esp, g_ebp, g_esi, g_edi;
static uint32_t g_cur_func, g_flag_k, g_flag_a, g_flag_b, g_flag_cf;
