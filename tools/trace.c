/* Optional Linux comparison only. Link to external mib-recomp object files.
   These wrappers observe function entries and defer to the existing reader.
   Addresses are from the two edition-specific symbol tables. */
#include <stdio.h>

#define OBSERVE(function, name)                    \
    extern void __real_##function(void);          \
    void __wrap_##function(void) {                \
        fprintf(stderr, "[openmib] " name "\n"); \
        __real_##function();                      \
    }

#ifdef OM_EN
OBSERVE(sub_00442CA0, "scene")
#elif defined(OM_IT)
OBSERVE(sub_00442D80, "scene")
#else
#error Select OM_EN or OM_IT using the verified build
#endif
OBSERVE(sub_00405D60, "shot")
