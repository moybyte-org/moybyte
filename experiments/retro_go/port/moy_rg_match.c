// What every module of the cart does the same way, so that a match's two
// consoles start one machine (moy_rg.h, THE SAME GAME ON TWO CONSOLES): the
// run is known for a match's, and on a chip memory from malloc is zeroed.
// A game has a row of its own on the pause card, Choose another game
// (rows), and in a match the console is told the emulator's state.
// The wall clock's pin is the clock's own (moy_time.c, moy_wasi.c).
#include <stdlib.h>
#include <string.h>

#include "moybyte/cart.h"
#ifdef __wasm__
#include "moybyte/app.h"                // a wasm module's messages: moybyte_on, moybyte_recv
#endif
#include "moy_rg.h"

int moy_rg_match(void) {
    static int match = -1;              // as the run started, which moy_sdl.c's init asks first
    if (match < 0) {
        match = moy_players() > 1;
    }
    return match;
}

// The pause card's row back to where the game was picked (cart.h's
// moybyte_menuitem), Choose another game: chosen, the run ends by its own
// door, at the library that opened it (runtime/system/cart_modules.py's
// `follows`), else at its caller. Every module calls this as its update
// starts: the first call puts the row up, but in a match, whose card has no
// rows of a game's. A native module hears the choice through the SDK's
// adapter (cart.h's moy_menu); a wasm module has none, and reads the
// console's message `moy_menu` here.
#define ROW "Choose another game"

void moy_menu(int32_t index) {
    if (index == 1) {
        moy_rg_save_end();
        moy_quit();
    }
}

static void rows(void) {
    static int up = -1;
    if (up < 0) {
        up = !moy_rg_match() && moybyte_menuitem(1, ROW, sizeof ROW - 1) > 0;
        #ifdef __wasm__
        if (up) {
            moybyte_on("moy_menu", 8, 1);
        }
        #endif
    }
    #ifdef __wasm__
    // A message's record: sdk/include/moybyte/os.h's moy_evq_ev_t, then its
    // arguments, a JSON array (`[1]`).
    static union {
        struct {
            uint32_t from, n;
            char app[48], name[24];
        } ev;
        char b[128];
    } m;
    while (up && moybyte_recv(m.b, sizeof m.b - 1) > 0) {
        const char *args = m.b + sizeof m.ev;
        if (strcmp(m.ev.name, "moy_menu") == 0 && args[0] == '[') {
            moy_menu(args[1] - '0');
        }
    }
    #endif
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

// -- the emulator's state (moy_rg.h, WHAT THE CONSOLES COMPARE) ------------------

static int32_t g_done = -1;             // the updates before this one
static uint32_t g_world;                // the state this update's start left, to be told

uint32_t moy_rg_hash(uint32_t h, const void *p, size_t n) {
    const uint8_t *b = p;
    for (; n >= 4; n -= 4, b += 4) {
        uint32_t w;
        memcpy(&w, b, 4);
        h = (h ^ w) * 16777619u;
    }
    for (; n > 0; n--) {
        h = (h ^ *b++) * 16777619u;
    }
    return h;
}

uint32_t moy_rg_ram(const void *ram, size_t n) {
    size_t at = 0;
#ifndef MOY_RG_STATE
    size_t parts = (n + MOY_RG_PART - 1) / MOY_RG_PART;
    if (parts > 1) {
        at = (size_t)g_done / MOYBYTE_MATCH_CHECK % parts * MOY_RG_PART;
        n = n - at < MOY_RG_PART ? n - at : MOY_RG_PART;
    }
#endif
    return ram != NULL ? moy_rg_hash(MOY_RG_HASH, (const uint8_t *)ram + at, n) : 0;
}

// The tick last: a reader that sees it finds its hash there.
#ifdef MOY_RG_STATE
#include <stdio.h>

static void state_put(uint32_t state) {
    static int32_t ticks;
    moy_pmem(STATE_MATCH, moy_rg_match(), 1);
    moy_pmem(STATE_HASH, (int32_t)state, 1);
    moy_pmem(STATE_TICK, ++ticks, 1);
    if (ticks % STATE_LINE == 0) {
        printf("RGS %d %d %08x\n", moy_rg_match(), (int)ticks, (unsigned)state);
    }
}
#endif

void moy_rg_stand(void) {
#ifdef MOY_RG_STATE
    state_put(moy_rg_state());
#endif
    if (moy_rg_match() && g_done % MOYBYTE_MATCH_CHECK == MOYBYTE_MATCH_AT) {
        uint32_t h = moy_rg_state();
        g_world = h != 0 ? h : 1;
    }
}

// The state the update before took is told here: the call waits for the
// console, and here the emulator runs beside it on a chip.
void moy_rg_update(void) {
    rows();
    g_done++;
    if (g_world != 0) {
        moybyte_match_digest(g_done - 1, (int32_t)g_world);
        g_world = 0;
    }
}
