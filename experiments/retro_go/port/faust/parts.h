// SPDX-License-Identifier: GPL-2.0-or-later
//
// Where a frame's time goes, in a `--bench` build of the Super Nintendo module:
// a PART in a function's body counts the core's cycles spent in it, less those
// in a PART inside it, on the thread that emulates. In any other build it is
// nothing. PART_AWAY is the time outside the core's frames.
#ifndef FAUST_PARTS_H
#define FAUST_PARTS_H
#include <stdint.h>
enum { PART_AWAY, PART_CPU, PART_SPC, PART_DSP, PART_DMA, PART_EVENTS, PART_DRAW, PARTS };
#ifdef SNES_PROF
#ifdef __cplusplus
extern "C" {
#endif
extern uint32_t faust_parts[PARTS];
extern uint32_t faust_part, faust_part_at;
#ifdef __cplusplus
}
static inline __attribute__((always_inline)) uint32_t faust_cycles(void) {
#ifdef __XTENSA__
    uint32_t t; __asm__ volatile ("rsr.ccount %0" : "=r"(t)); return t;
#else
    return 0;
#endif
}
static inline __attribute__((always_inline)) uint32_t faust_enter(uint32_t part) {
    const uint32_t now = faust_cycles(), was = faust_part;
    faust_parts[was] += now - faust_part_at;
    faust_part_at = now;
    faust_part = part;
    return was;
}
struct FaustPart { uint32_t was; inline __attribute__((always_inline)) FaustPart(uint32_t p) : was(faust_enter(p)) {}
                   inline __attribute__((always_inline)) ~FaustPart() { faust_enter(was); } };
#define PART(p) FaustPart part_##p(p)
#endif
#else
#define PART(p)
#endif
#endif
