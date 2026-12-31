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
// back) and band or fbn, moy_kernel_int.h). On a START boot -- never the
// recovery floor, a plain (moy_crash.h) or a REPL start, nor a VM's return -- with the
// switch kept on (moy_kernel_boot_anim_kept: Settings' Boot animation; off,
// first light draws the still logo), first light spawns the BOOT task on the
// core the VM is not on (MOY_TASK_BOOT) and waits only until it has lit the
// glass with the animation's first frame. The VM then boots beside it while
// the task plays moy_boot_anim.h's 3.8 s at up to MOY_BOOT_PLAY_FPS, each
// frame drawn through two bands of internal SRAM (its overdraw never
// reaching the PSRAM the VM boots in), one drawn while the other goes out
// through the panel's own path. Of each band only the columns where the
// frame can differ from what its target holds are drawn and sent
// (moy_boot_anim_frame_kept: what the moving parts cover now and covered in
// the target's last frame), and nothing of a band where nothing moved.
//
// On a panel written over a bus (the S3s' SPI) no frame of it is ever whole
// in memory: each band goes to the glass as it is drawn, as a window of its
// own (MOY_KERNEL_PANEL(band)), queued while the next is drawn, which
// leaves the bus to the card the VM reads; where the card shares the
// panel's bus (the T-Deck) the store's lock is held from a band's arm until
// it has landed, so a card transfer goes between two, and on the Guition S3
// the panel module turns each band onto its portrait glass (moy_fold_turn).
// The bands and, where they fit, the outline faces' scratch live in the
// flush engine's own bounce slots (MOY_KERNEL_PANEL(slot)), idle the whole
// lend, and the task's stack in PSRAM: the play takes no internal SRAM
// beside the booting VM, so it lowers neither the boot's low water nor,
// freed under the VM's lasting blocks, the idle desk's largest. The flush is
// lent to the task meanwhile (moy_flush.h's THE LEND): the console presents
// as ever, never waiting, and its last presented frame is kept as the one
// owed to the glass. On a panel that scans its own buffers
// (MOY_BOOT_PLAY_SCAN, the P4s' DSI) it plays in the panel's buffers 1 and
// 2, a whole band copied in by the DMA and a block of one by the PPA, or on
// a turned screen (the Guition P4's) each band turned in whole by the PPA,
// and paced by the glass: a frame waits for the switch to the one before,
// so it plays a frame a refresh where one is drawn inside a refresh
// (MOY_BOOT_PLAY_FPS there only names the slots it counts as dropped); a
// show the console makes is kept as the
// owed frame the same way (native/p4/moy_dsi). On either, the console draws
// no boot screen while it plays (moy_kernel.boot_held), a picture nobody
// would see.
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
// kept, or 0 (muted), is silence, and the speaker is not even started, only
// its memory made (moy_aud_out.c): the kernel never raises a console's volume.
//
// THE CLOCK. While the chime plays, the animation's time is the speaker's:
// the chime's first sample is heard at MOY_BOOT_ANIM_CHIME_MS, and when that
// is comes from the frames the mix has rendered and the speaker's clock
// (moy_aud_out_clock: a write's end plus the DMA ring), read again every
// frame, so the frame on the glass is the one for the note heard. Silent, it
// is the task's own clock from first light. Each frame is drawn for when it
// will be seen, its lead the frames before it measured: on a scanning panel
// the switch, over a bus half its bands. The figures say, for each of the
// chime's notes, how late the frame drawn for it was seen after the note was
// heard (beat_ms), and how late the task's own clock alone would have put it
// (beat_own_ms).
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
    uint32_t gap_at_ms;         // ...and the animation's time on glass through it
    uint32_t draw_us_max;       // the longest frame's draw
    uint32_t draw_us_sum;       // every frame's draw, summed (over frames: the mean)
    uint32_t owed;              // console frames shipped at the hand-back (0: none owed)
    int32_t chime;              // the level it played at, 0 silent; -1 none kept
    uint32_t lit_ms;            // first light, ms after the app's start
    bool done;                  // handed back
    // The chime's four notes (MOY_BOOT_PLAY_BEATS: C3 "da", E3, G3, B3): how
    // late the first frame drawn for each was seen after the note was heard,
    // ms (MOY_BOOT_SYNC_NONE: no chime heard), as drawn, and as the task's
    // own clock alone would have drawn it.
    int16_t beat_ms[4], beat_own_ms[4];
    uint32_t fails;             // draws or band outputs that failed, every frame's
} moy_boot_play_stats_t;
#define MOY_BOOT_SYNC_NONE INT16_MIN
// The notes' places in the animation, ms (moy_boot_anim.h's timeline).
#define MOY_BOOT_PLAY_BEATS {800, 1160, 1290, 1420}

// Whether this boot plays it (false: no panel, not a START boot, switched
// off, or no memory for its band, and first light draws the still logo
// instead).
bool moy_boot_play_started(void);
// Whether it holds the glass now: played, and not yet handed back. On a
// scanning panel its buffers are the animation's meanwhile, which draws in
// each only what moved since its last frame there, so the console writes
// none of them (modmoy_glass_dsi.c's black fill) and the animation leaves
// them black when it hands back.
bool moy_boot_play_holds(void);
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

// THE LIGHT. The panel's level as Settings' Brightness last set it
// (moy_loop.light_top), kept as the volume is, so a start lights the glass at
// it from the first picture; a plain start (moy_crash.h's moy_boot_plain)
// lights it at the default. The recovery floor alone lights at full.
#define MOY_LIGHT_LEAST 31      // Brightness 0's: the lowest, still lit
#define MOY_LIGHT_DEFAULT 159   // Brightness's own default (settings_model.LEVELS)
// `kept`, or the default for one no Brightness makes (none kept, too dark).
int moy_boot_light(int kept);
// The level a start lights at. Keep `level` (written only when it changes);
// whether it was written.
int moy_kernel_light(void);
bool moy_kernel_light_keep(int level);
// What the panel's light read as this start first lit it, and reads now: its
// driver's step or duty; -1 on a board with no panel.
int moy_kernel_lit_at(void);
int moy_kernel_light_now(void);
// Whether the next START boot plays the animation (Settings' Boot animation,
// moy_kernel.boot_anim): on until the console keeps it off.
bool moy_kernel_boot_anim_kept(void);
bool moy_kernel_boot_anim_keep(bool on);
// Whether a start mounts the card in the slot (Settings' Use SD card,
// moy_kernel.card): on until the console keeps it off. Off, the console's
// store is the internal flash and the card is never brought up, by the
// console or by the installer, which reads the same key (its card_up).
#define MOY_KERNEL_NVS "moy_kernel"
#define MOY_KERNEL_NVS_CARD "card"
// The screen the other way up (moy_screen.h), read by the installer too.
#define MOY_KERNEL_NVS_FLIP "flip"
bool moy_kernel_card_kept(void);
bool moy_kernel_card_keep(bool on);

#ifdef __cplusplus
}
#endif

#endif // MOY_BOOT_H
