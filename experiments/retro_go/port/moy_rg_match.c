// What every module of the cart does the same way, so that a match's two
// consoles start one machine (moy_rg.h, THE SAME GAME ON TWO CONSOLES): the
// run is known for a match's, and on a chip memory from malloc is zeroed.
// The wall clock's pin is the clock's own (moy_time.c, moy_wasi.c). In a
// --state build it also publishes a libretro core's state, as
// moy_rg_state.c does a Retro-Go core's.
#include <stdlib.h>

#include "moybyte/cart.h"
#include "moy_rg.h"

int moy_rg_match(void) {
    static int match = -1;              // as the run started, which moy_sdl.c's init asks first
    if (match < 0) {
        match = moy_players() > 1;
    }
    return match;
}

#ifndef __wasm__
// The cores take a console's RAM from malloc and not all clear it, so a game
// that reads RAM before it writes it would play on what this console's heap
// held, and a match on two different heaps (build.py links with
// --wrap=malloc; a wasm module's memory starts zeroed).
void *__wrap_malloc(size_t n) {
    return calloc(1, n);
}
#endif

#ifdef MOY_RG_STATE
#include <stdio.h>

// The tick last: a reader that sees it finds its hash there.
void moy_rg_state_put(uint32_t state) {
    static int32_t ticks;
    moy_pmem(STATE_MATCH, moy_rg_match(), 1);
    moy_pmem(STATE_HASH, (int32_t)state, 1);
    moy_pmem(STATE_TICK, ++ticks, 1);
    if (ticks % STATE_LINE == 0) {
        printf("RGS %d %d %08x\n", moy_rg_match(), (int)ticks, (unsigned)state);
    }
}

void *retro_get_memory_data(unsigned id);
size_t retro_get_memory_size(unsigned id);
#define SYSTEM_RAM 2                    // RETRO_MEMORY_SYSTEM_RAM

__attribute__((weak)) void *retro_get_memory_data(unsigned id) {
    (void)id;
    return NULL;
}

__attribute__((weak)) size_t retro_get_memory_size(unsigned id) {
    (void)id;
    return 0;
}

// FNV-1a over the RAM the updates before left, a word at a time.
void moy_rg_ram_state(void) {
    const uint32_t *ram = retro_get_memory_data(SYSTEM_RAM);
    size_t n = ram != NULL ? retro_get_memory_size(SYSTEM_RAM) / 4u : 0;
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ ram[i]) * 16777619u;
    }
    moy_rg_state_put(h);
}
#endif
