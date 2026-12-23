// The emulator's state as one number, for a build that checks two consoles'
// emulators against each other (build.py --state, match_check.py): FNV-1a
// over the core's memory and its CPU's registers. A --state build writes it
// into pmem cells STATE_TICK (the updates sampled) and STATE_HASH each
// update, from where the emulator waits (moy_rg_sample): the state the
// updates before left.
#include <stdint.h>
#include <stddef.h>

#include "moy_rg.h"

static uint32_t fnv(uint32_t h, const void *p, size_t n) {
    const uint8_t *b = p;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ b[i]) * 16777619u;
    }
    return h;
}

#if defined(MOY_RG_CORE_GBC)
#include "cpu.h"
#include "hw.h"

uint32_t moy_rg_state(void) {
    uint32_t h = 2166136261u;
    if (GB.rambanks != NULL) {
        h = fnv(h, GB.rambanks, 8 * 4096);
    }
    if (GB.vbanks != NULL) {
        h = fnv(h, GB.vbanks, 2 * 8192);
    }
    h = fnv(h, GB.ioregs, sizeof GB.ioregs);
    h = fnv(h, GB.oam, sizeof GB.oam);
    h = fnv(h, GB.pal, sizeof GB.pal);
    h = fnv(h, &GB.cycles, sizeof GB.cycles);
    h = fnv(h, &GB.frames, sizeof GB.frames);
    if (GB.cpu != NULL) {
        gb_cpu_t *c = GB.cpu;
        h = fnv(h, &c->pc, sizeof c->pc * 6);
        h = fnv(h, &c->timer, sizeof c->timer * 5);
    }
    return h;
}
#elif defined(MOY_RG_CORE_NES)
#include "nes/nes.h"

uint32_t moy_rg_state(void) {
    uint32_t h = 2166136261u;
    nes_t *n = nes_getptr();
    if (n == NULL || n->cpu == NULL || n->mem == NULL || n->ppu == NULL) {
        return h;
    }
    h = fnv(h, n->mem->ram, sizeof n->mem->ram);
    h = fnv(h, &n->cpu->pc_reg, sizeof n->cpu->pc_reg);
    h = fnv(h, &n->cpu->a_reg, 5);
    h = fnv(h, n->ppu->oam, sizeof n->ppu->oam);
    h = fnv(h, n->ppu->palette, sizeof n->ppu->palette);
    if (n->ppu->nametab != NULL) {
        h = fnv(h, n->ppu->nametab, 0x400 * 4);
    }
    h = fnv(h, &n->scanline, sizeof n->scanline);
    h = fnv(h, &n->cycles, sizeof n->cycles);
    return h;
}
#elif defined(MOY_RG_CORE_SMS)
#include "shared.h"

uint32_t moy_rg_state(void) {
    uint32_t h = 2166136261u;
    if (sms.wram != NULL) {
        h = fnv(h, sms.wram, 0x2000);
    }
    if (vdp.vram != NULL) {
        h = fnv(h, vdp.vram, 0x4000);
    }
    h = fnv(h, vdp.cram, sizeof vdp.cram);
    h = fnv(h, vdp.reg, sizeof vdp.reg);
    h = fnv(h, &Z80, offsetof(Z80_Regs, irq_callback));
    return h;
}
#elif defined(MOY_RG_CORE_PCE)
#include "pce.h"

uint32_t moy_rg_state(void) {
    uint32_t h = 2166136261u;
    if (PCE.RAM != NULL) {
        h = fnv(h, PCE.RAM, 0x2000);
    }
    if (PCE.VRAM != NULL) {
        h = fnv(h, PCE.VRAM, 0x8000 * 2);
    }
    h = fnv(h, PCE.SPRAM, sizeof PCE.SPRAM);
    h = fnv(h, PCE.Palette, sizeof PCE.Palette);
    h = fnv(h, &CPU, 7);                // pce.h: CPU is PCE.CPU
    h = fnv(h, &PCE.Cycles, sizeof PCE.Cycles);
    return h;
}
#else
uint32_t moy_rg_state(void) {
    return 0;
}
#endif
