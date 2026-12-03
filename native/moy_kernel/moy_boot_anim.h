// moy_boot_anim: the kernel's 3D boot animation (Concept 6, Kinetic Block
// Bridge; docs/design/boot_concepts/06_kinetic_bridge.html and
// docs/design/boot_and_setup_2026-12.md).
//
// Draws a real-time flat-shaded, 100% opaque 3D scene straight into the
// panel's RGB565 framebuffer using libmoy's integer triangle and circle
// rasterizers (native/moy_gfx/libmoy/moy.h) and moy_scr's banded rotation and
// outline wordmark (native/moy_gfx/moy_scr.h). No heap allocation, no Z-buffer
// (layered painter's order with per-layer depth sort), no floating-point math
// in per-pixel loops.
//
// Timeline (3800 ms total, synced to chime_moy_chosen.wav):
//   0    .. 800  ms : blocks flip up into a bridge ahead of rolling 16x16 Moy.
//   800  ms (C3 da) : Moy lands on the central keyframe block; diamond ring
//                     expands (the chime starts at MOY_BOOT_ANIM_CHIME_MS).
//   1160 ms (E3)    : bridge blocks re-stack into towers; left creations pop.
//   1290 ms (G3)    : capstones drop onto towers; right creations pop.
//   1420 ms (B3)    : Moy lifts with a 360-deg twirl, golden byte pops beside
//                     the notch, and lowercase `moybyte` enters below.
//   2550 .. 3550 ms : props exit and camera levels front-on to the exact
//                     pixel grid and palette of moy_boot_logo_render.
//   3550 .. 3800 ms : exact moy_boot_logo_render picture (moy_splash) so the
//                     handover to the boot splash has zero cut.
//
// Portable C: the host builds it beside moy_boot.c for tests/test_boot_anim.py.

#ifndef MOY_BOOT_ANIM_H
#define MOY_BOOT_ANIM_H

#include <stdbool.h>
#include <stdint.h>

#include "moy_recovery.h"

#ifdef __cplusplus
extern "C" {
#endif

// Animation duration and chime onset (C3 "da"), in milliseconds.
#define MOY_BOOT_ANIM_DURATION_MS 3800u
#define MOY_BOOT_ANIM_CHIME_MS    800u
// From here on every frame is the last one, the splash: a player draws it
// once and holds it to MOY_BOOT_ANIM_DURATION_MS.
#define MOY_BOOT_ANIM_STILL_MS    3550u

// Total duration of the boot animation in milliseconds.
uint32_t moy_boot_anim_duration_ms(void);

// Whether the animation has reached its final handover frame at `t_ms`.
bool moy_boot_anim_done(uint32_t t_ms);

// Draw the frame at `t_ms` into `fb` for geometry `g` on splash palette `pal`
// (moy_scr.h's MOY_SPLASH_PAL words; NULL selects Moy Day, moy_splash_day).
// At `t_ms >= MOY_BOOT_ANIM_DURATION_MS` the picture is identical to
// moy_boot_logo_render(fb, g, pal) to the pixel. Returns the number of draws
// that failed (0: none).
int moy_boot_anim_frame(uint16_t *fb, const moy_rgeom_t *g, const uint16_t *pal, uint32_t t_ms);

// What a target -- a framebuffer, or the glass of a panel written over a
// bus -- holds of the animation, kept by its player from one frame into it
// to the next. Zeroed, it holds nothing (every column is drawn).
#define MOY_BOOT_ANIM_KEEP_BANDS 80
typedef struct {
    bool held;                      // it holds the frame the rest describe
    uint16_t c1, c2;                // that frame's backdrop circles' colours
    int16_t lo[MOY_BOOT_ANIM_KEEP_BANDS], hi[MOY_BOOT_ANIM_KEEP_BANDS];
                                    // each band's columns its moving parts cover
} moy_boot_anim_keep_t;

// moy_boot_anim_frame into a target `keep` describes: of each band only the
// columns where the picture can differ from what the target holds are
// drawn, on the 8-pixel grid, and the pass's [dx0, dx1) names them to the
// band's out (moy_scr.h; none: dx1 <= dx0); every other column of the
// target is already this frame's. `keep` is then this frame's.
int moy_boot_anim_frame_kept(uint16_t *fb, const moy_rgeom_t *g, const uint16_t *pal, uint32_t t_ms,
                             moy_boot_anim_keep_t *keep);

#ifdef __cplusplus
}
#endif

#endif // MOY_BOOT_ANIM_H
