// A Retro-Go core's state as one number (moy_rg.h, WHAT THE CONSOLES
// COMPARE): its memory and its CPU's registers.
#include <stdint.h>
#include <stddef.h>

#include "moy_rg.h"

#if defined(MOY_RG_CORE_GBC)
#include "cpu.h"
#include "hw.h"

uint32_t moy_rg_state(void) {
    uint32_t h = MOY_RG_HASH;
    if (GB.rambanks != NULL) {
        h = moy_rg_hash(h, GB.rambanks, 8 * 4096);
    }
    if (GB.vbanks != NULL) {
        h = moy_rg_hash(h, GB.vbanks, 2 * 8192);
    }
    h = moy_rg_hash(h, GB.ioregs, sizeof GB.ioregs);
    h = moy_rg_hash(h, GB.oam, sizeof GB.oam);
    h = moy_rg_hash(h, GB.pal, sizeof GB.pal);
    h = moy_rg_hash(h, &GB.cycles, sizeof GB.cycles);
    h = moy_rg_hash(h, &GB.frames, sizeof GB.frames);
    if (GB.cpu != NULL) {
        gb_cpu_t *c = GB.cpu;
        h = moy_rg_hash(h, &c->pc, sizeof c->pc * 6);
        h = moy_rg_hash(h, &c->timer, sizeof c->timer * 5);
    }
    return h;
}
#elif defined(MOY_RG_CORE_NES)
#include "nes/nes.h"

uint32_t moy_rg_state(void) {
    uint32_t h = MOY_RG_HASH;
    nes_t *n = nes_getptr();
    if (n == NULL || n->cpu == NULL || n->mem == NULL || n->ppu == NULL) {
        return h;
    }
    h = moy_rg_hash(h, n->mem->ram, sizeof n->mem->ram);
    h = moy_rg_hash(h, &n->cpu->pc_reg, sizeof n->cpu->pc_reg);
    h = moy_rg_hash(h, &n->cpu->a_reg, 5);
    h = moy_rg_hash(h, n->ppu->oam, sizeof n->ppu->oam);
    h = moy_rg_hash(h, n->ppu->palette, sizeof n->ppu->palette);
    if (n->ppu->nametab != NULL) {
        h = moy_rg_hash(h, n->ppu->nametab, 0x400 * 4);
    }
    h = moy_rg_hash(h, &n->scanline, sizeof n->scanline);
    h = moy_rg_hash(h, &n->cycles, sizeof n->cycles);
    return h;
}
#elif defined(MOY_RG_CORE_SMS)
#include "shared.h"

uint32_t moy_rg_state(void) {
    uint32_t h = MOY_RG_HASH;
    if (sms.wram != NULL) {
        h = moy_rg_hash(h, sms.wram, 0x2000);
    }
    if (vdp.vram != NULL) {
        h = moy_rg_hash(h, vdp.vram, 0x4000);
    }
    h = moy_rg_hash(h, vdp.cram, sizeof vdp.cram);
    h = moy_rg_hash(h, vdp.reg, sizeof vdp.reg);
    h = moy_rg_hash(h, &Z80, offsetof(Z80_Regs, irq_callback));
    return h;
}
#elif defined(MOY_RG_CORE_PCE)
#include "pce.h"

uint32_t moy_rg_state(void) {
    uint32_t h = MOY_RG_HASH;
    if (PCE.RAM != NULL) {
        h = moy_rg_hash(h, PCE.RAM, 0x2000);
    }
    if (PCE.VRAM != NULL) {
        h = moy_rg_hash(h, PCE.VRAM, 0x8000 * 2);
    }
    h = moy_rg_hash(h, PCE.SPRAM, sizeof PCE.SPRAM);
    h = moy_rg_hash(h, PCE.Palette, sizeof PCE.Palette);
    h = moy_rg_hash(h, &CPU, 7);                // pce.h: CPU is PCE.CPU
    h = moy_rg_hash(h, &PCE.Cycles, sizeof PCE.Cycles);
    return h;
}
#else
#error "a core with no state of its own to compare"
#endif
