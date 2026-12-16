// moy_code_uses: the extents of the code area one Lua state keeps while it
// lives (native/moy_store/moy_code.h, THE STATES' USES), in a header of the
// kernel's, which every build has, for the state's owners (native/moycore)
// to embed with no more of the area's.
#ifndef MOY_CODE_USES_H
#define MOY_CODE_USES_H

#include <stdint.h>

#define MOY_CODE_USES 16                    // the extents one state keeps
typedef struct moy_code_uses {
    uint32_t at[MOY_CODE_USES];
    uint8_t n;
} moy_code_uses_t;

// Every use `u` records given back (the state that took them has closed),
// and the record emptied.
void moy_code_uses_end(moy_code_uses_t *u);

#endif
