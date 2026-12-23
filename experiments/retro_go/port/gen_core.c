// clownmdemu's files that call its VDP's drawing and its Z80, compiled here
// with those calls renamed, so they come to the frontend first (gen.c): a
// line that is not shown is not drawn, and a --prof build times each part.
// A linker's --wrap would do the same, but not across a module that is
// compiled as one program.
#include "clownmdemu.h"
#include "bus-common.h"

void gen_vdp_end_scanline(VDP *vdp, cc_u16f scanline, VDP_ScanlineRenderedCallback done, const void *user);
#define VDP_EndScanline gen_vdp_end_scanline

// The Z80 runs where bus-z80.c catches it up, its one call to SyncCPUCommon.
#ifdef GEN_PROF
void gen_z80_sync(ClownMDEmu *clownmdemu, SyncCPUState *sync, cc_u32f target_cycle, cc_bool cpu_not_running,
                  SyncCPUCommonCallback callback, const void *user_data);
#define SyncCPUCommon gen_z80_sync
#endif
#include "bus-z80.c"
#undef SyncCPUCommon

#include "bus-main-m68k.c"
#include "clownmdemu.c"
