// moy_recovery: what the kernel says when the console cannot come up, and its
// own screen while no VM runs and the web console serves.
//
// THE FLOOR comes up when the VM fails to start (its first heap area is not
// there, or the console's boot ends before boot_ok), the boot-loop guard
// trips or the console crashed its crash count's limit of boots in a row
// (moy_crash.h), and only on a boot no VM ran in (moy_kernel.c). Its screen
// is the recovery console (native/moy_sh/moy_sh_floor.h): the Terminal's face
// under the lines moy_recovery_view makes here and the choices Try again
// (RETRY: the VM as usual), Safe start (SAFE: system/settings neither read
// nor written, the defaults, a fill for the wallpaper) and Reboot (a restart
// with the counts started over); `repl` (REPL: main.py skipped) is a typed
// word only. Serial drives every floor, the headless one included: while the
// VM is down the kernel drains the console's RX ring and reads `retry`,
// `safe`, `reboot` and `repl`, runs `sh LINE` in the C shell (the card is
// brought up from C as the floor starts, moy_store_card_up), answers `state`
// with "screen": "recovery", takes `type TEXT`, `key N` and `tap X Y` into the
// screen's input and answers `screen` with what the face shows, and prints
// `KERNEL recovery reason=<r> sel=<choice> crc=<the screen's crc32>` with its
// lines, its input, its buttons' boxes and its hint every five seconds, which
// is how tools/kernel_gate.py drives a board. `sel` is the choice the floor
// takes on its own: SAFE where no input came up and the board names an idle
// time (MOY_KERNEL_IDLE_SAFE_MS: the headless Zero, a Guition P4 whose touch
// failed its upload), after that long with nothing typed; RETRY elsewhere,
// where it takes none. `sel=` names stay RETRY, SAFE and REPL.
//
// The web-console screen is drawn here in the 2026-10 look, through moy_scr
// (native/moy_gfx/moy_scr.h) and the outline faces compiled into C, straight
// into a panel module's framebuffer 0: the shell's page without its QR, on the
// ground the boot splash draws on. No canvas state, no compositor, no PPA, no
// allocation: a turned panel draws through the band the caller lends, and the
// faces through its scratch. Portable C: the host builds it for
// tests/test_moy_kernel.py, which renders every console's geometry.
//
// The screen is LOGICAL landscape (w x h); `rot` turns it onto the panel's
// framebuffer counter-clockwise, the PPA's convention (device/dsi_panel.py's
// rotate_rect): 90 maps (x, y) to (y, w-1-x), 270 maps it to (h-1-y, x).

#ifndef MOY_RECOVERY_H
#define MOY_RECOVERY_H

#include <stddef.h>
#include <stdint.h>

#include "moy_crash.h"

// The screens draw only where the image carries moy_gfx's raster; an image
// without it (the headless Zero) has no panel, and its floor is serial only.
#if __has_include("moy_scr.h")
#define MOY_KERNEL_SCR 1
#include "moy_scr.h"
#else
#define MOY_KERNEL_SCR 0
#endif

#ifdef __cplusplus
extern "C" {
#endif

struct moy_scr;

typedef struct {
    int w, h;                        // the logical screen
    int fb_w, fb_h;                  // the framebuffer, panel-native
    int rot;                         // 0, 90, 180 or 270
    int swap;                        // the framebuffer holds RGB565 high byte first
    int touch;                       // a touch-only board: the handheld screen's touch sizes
    uint16_t *band;                  // a turned panel's band, w * band_rows pixels
    int band_rows;
    void *scratch;                   // lent to the outline faces (moy_path_lend)
    size_t scratch_n;
    // where a drawn band goes instead of the framebuffer (moy_scr.h's `out`)
    void (*band_out)(struct moy_scr *s, void *ctx);
    void *band_ctx;
} moy_rgeom_t;

#define MOY_RV_LINES   8
#define MOY_RV_COLS    64
#define MOY_RV_CHOICES 3             // RETRY, SAFE, REPL: MOY_BOOT_START + index

typedef struct {
    char line[MOY_RV_LINES][MOY_RV_COLS];
    int nlines;
    char hint[MOY_RV_COLS];
} moy_rview_t;

// GOING BACK. An update that has not confirmed itself (moy_ota_health.py) goes
// back by its restarts, which the installer counts (moy_install.h, THE BOOT
// LADDER), and a floor that waits for somebody makes none. So on such an image
// the floor restarts by itself after a time in which nobody touched, typed or
// sent it a character: any of them ends that for this boot, and the hint counts
// the time down. How long, in ms, 0 where it stays: with the installer's note
// (moy_ota.h's MOY_INSTALLER_BACK) that the old image is there, a moment; with
// its note that there is none, never, the floor's choices being what is left.
// An installer from before the note leaves `note` -1: never where the card
// reads and has no old image (`card` 0), else long enough to read the floor
// and pick. Each restart spends the count, so it ends: in the old image, or in
// the installer's own wait.
#define MOY_RV_BACK_MS 15000
#define MOY_RV_LOOK_MS 300000
int moy_recovery_back_ms(bool unconfirmed, int note, int card);

// The geometry, with no band and no scratch.
void moy_rgeom_init(moy_rgeom_t *g, int w, int h, int rot, int swap);

// The lines the screen says: why it is up (line 0), what the record names,
// the firmware, and with `serial` the words serial takes. `rec` may be NULL.
void moy_recovery_view(moy_rview_t *v, int why, const moy_crash_rec_t *rec,
                       const char *label, const char *hint, int serial);

// What the plain web-console screen says, from the web console's URL
// ("http://a.b.c.d[:port]/"): the sentence and the address; with no address,
// that the console is restarting. It has no QR, so it mints no pairing token:
// a paired browser signs in, a new one pairs by the console's password.
void moy_web_screen_view(moy_rview_t *v, const char *url);
// The screen on `pal`'s ground (moy_scr.h's splash palette; NULL: Moy Day).
int moy_web_screen_render(uint16_t *fb, const moy_rgeom_t *g, const moy_rview_t *v,
                          const uint16_t *pal);

// The serial protocol's name for a choice: RETRY, SAFE or REPL
// (tools/kernel_gate.py parses it), whatever the screen says.
const char *moy_recovery_choice_name(int choice);

#ifdef __cplusplus
}
#endif

#endif // MOY_RECOVERY_H
