// A Retro-Go core's battery memory, opened as the game's save (moy_rg.h, THE
// SAVE): each front end calls moy_rg_core_save once its ROM is in and reset
// (moybyte.patch), before the first frame. PC Engine's core has no such
// memory: a HuCard holds none.
#include <stdint.h>
#include <string.h>
#include <time.h>

#include "moy_rg.h"
#include "rg_system.h"

#if defined(MOY_RG_CORE_GBC)
#include "hw.h"

// THE CLOCK. An MBC3's clock is 48 bytes after the cartridge's RAM, as
// gnuboy's own save file and VBA's keep them: seconds, minutes, hours, days
// and flags, the five latched, then the console's clock when written, 64
// bits. A load moves the clock on by the time the console's has run since,
// where the console's was set at both ends; else it goes on from where it
// stood (a wasm module's clock is its run's own, so its game's stands while
// the game is closed).
#define CLOCK_SET 1600000000u           // a console's clock before this was never set
static uint32_t g_clock[12];

static void clock_fill(void) {
    const gb_rtc_t *r = &cart.rtc;
    uint64_t now = (uint64_t)time(NULL);
    uint32_t v[12] = {(uint32_t)r->s, (uint32_t)r->m, (uint32_t)r->h, (uint32_t)r->d,
                      (uint32_t)r->flags, (uint32_t)r->regs[0], (uint32_t)r->regs[1],
                      (uint32_t)r->regs[2], (uint32_t)r->regs[3], (uint32_t)r->regs[4],
                      (uint32_t)now, (uint32_t)(now >> 32)};
    memcpy(g_clock, v, sizeof v);
}

static void clock_take(void) {
    gb_rtc_t *r = &cart.rtc;
    const uint32_t *v = g_clock;
    uint64_t then = v[10] | (uint64_t)v[11] << 32, now = (uint64_t)time(NULL);
    uint64_t at = (((uint64_t)(v[3] % 365u) * 24u + v[2] % 24u) * 60u + v[1] % 60u) * 60u
                  + v[0] % 60u;
    r->flags = (int)v[4];
    for (int i = 0; i < 5; i++) {
        r->regs[i] = (int)v[5 + i];
    }
#ifndef __wasm__
    if (!(r->flags & 0x40) && then > CLOCK_SET && now > then) {
        at += now - then;
    }
#else
    (void)then, (void)now;
#endif
    r->s = (int)(at % 60u);
    r->m = (int)(at / 60u % 60u);
    r->h = (int)(at / 3600u % 24u);
    r->d = (int)(at / 86400u % 365u);
    r->ticks = 0;
}

void moy_rg_core_save(void) {
    if (!cart.has_battery || cart.ramsize <= 0 || cart.rambanks == NULL) {
        return;
    }
    moy_rg_save_t s = {cart.rambanks, (uint32_t)cart.ramsize * 8192u, NULL, 0, NULL};
    if (cart.has_rtc) {
        s.tail = g_clock;
        s.tail_n = sizeof g_clock;
        s.fill = clock_fill;
    }
    int32_t got = moy_rg_save_open(rg_system_get_app()->romPath, &s);
    if (cart.has_rtc && (uint32_t)got == s.cap + s.tail_n) {
        clock_take();
    }
}
#elif defined(MOY_RG_CORE_NES)
#include "nes/nes.h"

void moy_rg_core_save(void) {
    const rom_t *c = nes_getptr()->cart;
    if (c == NULL || !c->battery || c->prg_ram_banks < 1 || c->prg_ram == NULL) {
        return;
    }
    moy_rg_save_t s = {c->prg_ram, (uint32_t)c->prg_ram_banks * ROM_PRG_BANK_SIZE, NULL, 0, NULL};
    moy_rg_save_open(rg_system_get_app()->romPath, &s);
}
#elif defined(MOY_RG_CORE_SMS)
#include "shared.h"

// A cartridge does not say whether its RAM has a battery: the file is made
// at the RAM's first change.
void moy_rg_core_save(void) {
    if (cart.sram == NULL) {
        return;
    }
    moy_rg_save_t s = {cart.sram, 0x8000u, NULL, 0, NULL};
    moy_rg_save_open(rg_system_get_app()->romPath, &s);
}
#else
void moy_rg_core_save(void) {
}
#endif
