// SPDX-License-Identifier: AGPL-3.0-or-later
// Partly clownmdemu's, Copyright Clownacy.
//
// clownmdemu's files that call its VDP's drawing, its FM chip and its Z80,
// compiled here with those calls renamed, so they come to the frontend first
// (gen.c): a line that is not shown is not drawn, and a --prof build times
// each part.
// A linker's --wrap would do the same, but not across a module that is
// compiled as one program.
#include "gen_pages.h"
// A cartridge in pages has no buffer: what the bus reads of it, for the video
// chip's DMA too, comes from its pages.
#define CLOWNMDEMU_CARTRIDGE_WORD(clownmdemu, index) \
    (gen_paged ? gen_page((index) / (GEN_PAGE / 2))[(index) % (GEN_PAGE / 2)] : (clownmdemu)->cartridge_buffer[index])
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
#define P_Z80 2
#ifdef GEN_PROF
int gen_prof(int part);                 // gen.c
#else
#define gen_prof(part) (part)
#endif
// What it writes through the 68000's bus the 68000 has to know of: a loop of
// its may be waiting for it (gen_m68kconf.h).
#include "bus-main-m68k.h"
extern unsigned int g_gen_touched;
void gen_m68k_catch_up(void);           // gen_m68k.c
static void gen_z80_bus_write(const void *user, cc_u32f address_word, cc_bool high, cc_bool low,
                              cc_bool *terminate_early, cc_u16f value, CycleMegaDrive target) {
    gen_m68k_catch_up();
    g_gen_touched++;
    M68kWriteCallbackWithCycle(user, address_word, high, low, terminate_early, value, target);
}
#define M68kWriteCallbackWithCycle gen_z80_bus_write
#ifndef GEN_PLAIN_Z80
// It is MAME's (gen_z80.cpp) in the core's own place, behind the calls the
// core makes of that one. Its reads of the cartridge, through the 68000's
// bus, take the direct path (gen_bus.h) where there is one, as the bus's own
// would leave things.
#include "gen_bus.h"
#include "gen_z80.h"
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

static CPUCallbackUserData *g_user;     // the frame's, while the Z80 runs

static void gen_z80_sync(SyncCPUState *sync, cc_u32f target, cc_bool stopped,
                         const ClownZ80_ReadAndWriteCallbacks *callbacks) {
    if (sync->current_cycle >= target) {
        return;
    }
    if (!stopped) {
        int was = gen_prof(P_Z80);
        g_user = (CPUCallbackUserData *)callbacks->user_data;
        gen_z80_ram = g_user->clownmdemu->state.z80.ram;
        sync->terminate_early = cc_false;
        *sync->cycle_countdown = (cc_u16l)(gen_z80_run((uint32_t)sync->current_cycle + *sync->cycle_countdown,
                                                       (uint32_t)target) - target);
        gen_prof(was);
    }
    sync->current_cycle = target;
}
#define SyncCPUCommon(emu, sync, target, stopped, callback, callbacks) gen_z80_sync(sync, target, stopped, callbacks)
#include "bus-z80.c"

// The sound chips and the 68000's bus are caught up to the instruction that asks.
uint8_t gen_z80_read(uint16_t a) {
    SyncCPUState *sync = &g_user->sync.z80;
    sync->current_cycle = gen_z80_at;
    uint8_t v = (uint8_t)Z80ReadCallback(g_user, a);
    gen_z80_stop |= sync->terminate_early;
    return v;
}

void gen_z80_write(uint16_t a, uint8_t v) {
    SyncCPUState *sync = &g_user->sync.z80;
    sync->current_cycle = gen_z80_at;
    Z80WriteCallback(g_user, a, v);
    gen_z80_stop |= sync->terminate_early;
}

void ClownZ80_Constant_Initialise(void) {
    gen_z80_init();
}

void ClownZ80_State_Initialise(ClownZ80_State *state) {
    (void)state;
    gen_z80_reset();
}

void ClownZ80_Reset(ClownZ80_State *state) {
    (void)state;
    gen_z80_reset();
}

void ClownZ80_Interrupt(ClownZ80_State *state, cc_bool on) {
    (void)state;
    gen_z80_interrupt(on);
}

cc_u16f ClownZ80_DoInstruction(ClownZ80_State *state, const ClownZ80_ReadAndWriteCallbacks *callbacks) {
    (void)state, (void)callbacks;
    return 0;                           // named by bus-z80.c alone, and never called
}
#undef M68kReadCallbackWithCycle
#else
#ifdef GEN_PROF
void gen_z80_sync(ClownMDEmu *clownmdemu, SyncCPUState *sync, cc_u32f target_cycle, cc_bool cpu_not_running,
                  SyncCPUCommonCallback callback, const void *user_data);
#define SyncCPUCommon gen_z80_sync
#endif
#include "bus-z80.c"
#endif
#undef SyncCPUCommon
#undef M68kWriteCallbackWithCycle

#include "bus-main-m68k.c"
#include "clownmdemu.c"
