// moy_boot: the kernel's first light (docs/history/kernel_survival_2026-10.md §7.4,
// the owner's answer 9 in §13). Before any VM exists the kernel brings the
// panel up, draws the boot logo into framebuffer 0 and lights the glass; the
// console's themed boot screen follows once Python is up.
//
// The logo is runtime/shell/console.py's draw_splash with no track and no status,
// to the pixel, because both are moy_scr's splash (native/moy_gfx/moy_scr.h):
// Moy at min(w, h) / 56 times (at least 3) over the `moybyte` wordmark in the
// bold outline face, on the stored theme's ground -- the palette the console
// keeps in the kernel's NVS (moy_kernel.splash), Moy Day before there is one.
// The two are one picture or the machine appears to start twice;
// tests/test_moy_kernel.py renders both on the host and holds them equal on
// every console's geometry.
//
// Portable C, no allocation: the host builds it beside moy_recovery.c.

#ifndef MOY_BOOT_H
#define MOY_BOOT_H

#include <stdbool.h>
#include <stdint.h>

#include "moy_recovery.h"

#ifdef __cplusplus
extern "C" {
#endif

// The draws that failed (0: none). `pal` NULL is Moy Day's.
int moy_boot_logo_render(uint16_t *fb, const moy_rgeom_t *g, const uint16_t *pal);

// The board half (moy_kernel.c): the kernel lit the glass with the logo this
// boot, so a compositor coming up keeps the light on and the picture showing.
bool moy_boot_lit(void);

// The splash's palette (moy_scr.h's MOY_SPLASH_PAL words) into `out`: 1
// the one the console keeps, 0 Moy Day's while none is kept, -1 on a board
// with no panel (nothing written).
int moy_kernel_splash_pal(uint16_t *out);
// Keep `pal` for the next boot's first light (NVS); whether it was written
// (false too when it is already the one kept).
bool moy_kernel_splash_keep(const uint16_t *pal);

// THE BOOT ANIMATION (moy_boot_play.c, on a board whose mpconfigboard.h sets
// MOY_KERNEL_BOOT_PLAY: its panel module offers MOY_KERNEL_PANEL(blit|lend|
// back), moy_kernel_int.h). On a START boot -- never the recovery floor, a
// SAFE or a REPL start, nor a VM's return -- first light spawns the BOOT task
// on the core the VM is not on (MOY_TASK_BOOT) and waits only until it has
// lit the glass with the animation's first frame. The VM then boots beside
// it while the task plays moy_boot_anim.h's 3.8 s at up to
// MOY_BOOT_PLAY_FPS, each frame drawn through a band of internal SRAM (its
// overdraw never reaching the PSRAM the VM boots in) and presented through
// the panel's own path. On a banded panel (the S3s) it plays in two frames
// of its own in PSRAM and the flush is lent to it (moy_flush.h's THE LEND):
// the console draws and presents as ever, never waiting, and its last
// presented frame is kept as the one owed to the glass. On a panel that
// scans its own buffers (MOY_BOOT_PLAY_SCAN, the P4s' DSI) it plays in the
// panel's buffers 1 and 2, each band copied in by DMA, and the console holds
// its boot screen meanwhile (moy_boot_play_wait); a show it makes is kept as
// the owed frame the same way (native/p4/moy_dsi).
//
// AN OS READY EARLY: the animation FINISHES. It holds the glass to its last
// frame, the splash to the pixel, and then ships the console's owed frame --
// its boot screen, or its desk if the desk came first -- so the handover is
// the splash becoming the console's picture with no cut. On a banded panel
// the VM never waits: a desk ready before 3.8 s runs (and takes input)
// unseen until then. On a scanning panel the desk's first frame waits for
// the end instead (moy_boot_play_wait), since the animation plays in the
// buffers it would draw into; no P4 reaches its desk that early. The owner's
// showpiece and its chime are never cut short.
//
// THE CHIME (moy_chime.h) plays from the same task through the mix's
// background stream (moy_aud.h), its first frame -- the "da" -- reaching the
// speaker at MOY_BOOT_ANIM_CHIME_MS (the output's ring depth ahead), at the
// console's level as kept for the kernel (moy_kernel_volume_kept). No level
// kept, or 0 (muted), is silence, and the speaker is not even started: the
// kernel never raises a console's volume.
//
// It draws beside the VM, so what it draws through is the task's own: its
// band and frames, and moy_path's scratch (per task). The one global it
// shares is the raster's wire order (moy_gfx_base.h), which it sets to the
// panel's, as the console's canvases do: the same value.
//
// The glass is the console's again once the task hands it back; the task's
// frames are freed then, and the task ends with the chime.
typedef struct {
    uint32_t frames;            // moving frames presented, the first included (over
                                // MOY_BOOT_ANIM_STILL_MS: the frame rate)
    uint32_t dropped;           // MOY_BOOT_PLAY_FPS's slots that got no frame
    uint32_t played_ms;         // first frame to the hand-back
    uint32_t gap_ms_max;        // the longest between two frames
    uint32_t draw_us_max;       // the longest frame's draw
    uint32_t draw_us_sum;       // every frame's draw, summed (over frames: the mean)
    uint32_t owed;              // console frames shipped at the hand-back (0: none owed)
    int32_t chime;              // the level it played at, 0 silent; -1 none kept
    uint32_t lit_ms;            // first light, ms after power-on
    bool done;                  // handed back
} moy_boot_play_stats_t;

// Whether this boot plays it (false: no panel, not a START boot, or no PSRAM
// for its frames, and first light draws the still logo instead).
bool moy_boot_play_started(void);
// The figures so far; false where no animation played this boot.
bool moy_boot_play_stats(moy_boot_play_stats_t *out);
// Until the glass is the console's, on a board whose panel scans its own
// buffers (MOY_BOOT_PLAY_SCAN, the P4s' DSI): there the animation plays in
// the buffers the console draws into, so the console's boot screen is not
// drawn while it plays (runtime/boot/device_boot.py) and a desk ready before
// its end draws its first frame after it (start_frames waits here). At once
// elsewhere, and where none plays.
void moy_boot_play_wait(void);

// The console's level, 0..7, as the console last set it (moy_audio.volume),
// kept in NVS for the next boot's chime; -1 while none is kept.
int moy_kernel_volume_kept(void);
// Keep `level` (written only when it changes); whether it was written.
bool moy_kernel_volume_keep(int level);

#ifdef __cplusplus
}
#endif

#endif // MOY_BOOT_H
