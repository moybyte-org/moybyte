// clownmdemu's files that call its VDP's drawing, its FM chip and its Z80,
// compiled here with those calls renamed, so they come to the frontend first
// (gen.c): a line that is not shown is not drawn, and a --prof build times
// each part.
// A linker's --wrap would do the same, but not across a module that is
// compiled as one program.
#include "clownmdemu.h"
#include "bus-common.h"

void gen_vdp_end_scanline(VDP *vdp, cc_u16f scanline, VDP_ScanlineRenderedCallback done, const void *user);
#define VDP_EndScanline gen_vdp_end_scanline

// The FM chip is two (gen_beside.c), and what the core does to its own comes
// by there.
#ifndef GEN_PLAIN_FM
void gen_fm_address(FM *fm, cc_u8f port, cc_u8f address);
void gen_fm_data(FM *fm, cc_u8f data);
void gen_fm_reset(FM *fm);
#define FM_DoAddress gen_fm_address
#define FM_DoData gen_fm_data
#define FM_Initialise gen_fm_reset
#endif

// The Z80 runs where bus-z80.c catches it up, its one call to SyncCPUCommon.
#ifdef GEN_PROF
void gen_z80_sync(ClownMDEmu *clownmdemu, SyncCPUState *sync, cc_u32f target_cycle, cc_bool cpu_not_running,
                  SyncCPUCommonCallback callback, const void *user_data);
#define SyncCPUCommon gen_z80_sync
#endif
// Its reads of the cartridge, through the 68000's bus, take the direct path
// (gen_bus.h) where there is one, as the bus's own would leave things.
#ifndef GEN_PLAIN_Z80
#include "bus-main-m68k.h"
#include "gen_bus.h"
static cc_u16f gen_z80_bus_read(const void *user, cc_u32f address_word, cc_bool high, cc_bool low,
                                cc_bool *terminate_early, CycleMegaDrive target) {
    const cc_u16l *word = gen_bus_word((unsigned int)address_word * 2);
    if (word == NULL) {
        return M68kReadCallbackWithCycle(user, address_word, high, low, terminate_early, target);
    }
    ((CPUCallbackUserData *)user)->m68k_terminate_early = terminate_early;
    return *word;
}
#define M68kReadCallbackWithCycle gen_z80_bus_read
#endif
#include "bus-z80.c"
#undef M68kReadCallbackWithCycle
#undef SyncCPUCommon

#include "bus-main-m68k.c"
#include "clownmdemu.c"
