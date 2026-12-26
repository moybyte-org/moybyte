// moy_chrome: the chrome drawn over a cart and the shell's bar, one body each
// (docs/history/kernel_cartpath_2026-10.md §3.5): the strip (the crash and tool bars,
// the band and right zone every bar shares), the error
// and notice panel, the system menu and its ABOUT box, the notice banner and
// the achievement toast.
//
// A PIECE IS A DISPLAY LIST. Each builder lays its piece out as a short list
// of the canvas verbs it is made of -- rect, rectb, print, a 12x12 glyph, a
// bar icon -- in palette indices, so the one body is drawn two ways: replayed
// through a VM's canvas (runtime/shell/chrome.py's `replay`; the canvas keeps its
// damage, its sprite-batch order and a web view's recording), or rasterised
// here into an RGB565 buffer by the same kernels the canvas verbs end in
// (moy_gfx_kernels.h; text by the one text path, moy_text.h; a glyph by
// native/moy_ui's one glyph raster, over its vocabulary), for a frame the
// kernel draws with no VM call. The two agree pixel for pixel
// (tests/test_moy_chrome.py).
//
// THE WORDS are the string table's (native/moy_spine/moy_str.h), and each
// text op carries its source: TABLE for the table's, PY for text a caller
// passed in (titles, the clock, menu rows), never LIT
// (tests/test_ui_strings.py).
//
// THE INKS are the shell's: its theme's roles and its named palette, resolved
// to indices by the shell and handed over (moy_chrome_set_inks) whenever it
// draws, so the kernel's own frames use the theme the shell last drew with.
//
// THE KERNEL'S STATE: the notice banner, the toast and the notification
// banner with their deadlines (one each; a second replaces the first), which
// the kernel's run reads to draw over its frame.

#ifndef MOY_CHROME_H
#define MOY_CHROME_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_CHROME_OPS 128
#define MOY_CHROME_TEXT 1536

enum { MOY_CH_RECT = 1, MOY_CH_RECTB = 2, MOY_CH_TEXT = 3, MOY_CH_GLYPH = 4, MOY_CH_ICON = 5 };

typedef struct {
    uint8_t op;
    uint8_t c;                  // palette index 0-127 (TEXT, RECT, RECTB, GLYPH); the raster has
                                // a cart's 64 and takes the low 6 bits
    uint8_t scale;              // TEXT: its scale; GLYPH/ICON: 0 is the canvas's own
    uint8_t src;                // TEXT: its source (moy_text.h); a LIT is never drawn
    int16_t x, y, w, h;         // GLYPH: its rect; ICON: x, y
    uint16_t s, n;              // TEXT: the string; GLYPH/ICON: the kind's name
} moy_chrome_op_t;

typedef struct {
    uint16_t n, tn;
    bool full;                  // a piece outgrew the list: it is cut, not wrong
    moy_chrome_op_t op[MOY_CHROME_OPS];
    char text[MOY_CHROME_TEXT];
} moy_chrome_list_t;

// The inks, in this order: the named palette the chrome uses, then the
// theme's roles.
enum {
    MOY_INK_BLACK, MOY_INK_WHITE, MOY_INK_RED, MOY_INK_ORANGE, MOY_INK_YELLOW,
    MOY_INK_PEACH, MOY_INK_DARK_BLUE, MOY_INK_DARK_PURPLE, MOY_INK_LIGHT_GREY,
    MOY_INK_DARK_GREY,
    MOY_INK_BAR, MOY_INK_BAR_EDGE, MOY_INK_CHROME, MOY_INK_CHROME_DIM, MOY_INK_SURFACE,
    MOY_INK_BORDER, MOY_INK_INK, MOY_INK_INK_DIM, MOY_INK_PLAY, MOY_INK_PANEL, MOY_INK_EDGE,
    MOY_INKS,
};

// The theme: the inks above and whether its bar is light.
void moy_chrome_set_inks(const int16_t inks[MOY_INKS], bool bar_light);

void moy_chrome_clear(moy_chrome_list_t *l);

// -- the pieces -----------------------------------------------------------------

// The panel the kernel's own run leaves when it refuses or stops a cart (the
// shell's stop card is shell_cards.PauseMenu's): `notice` is the calmer
// one (a cart this console cannot hold), titled `title` ("" or NULL: the
// table's default for its kind); `text` word-wrapped; the hint names the way
// out.
void moy_chrome_panel(moy_chrome_list_t *l, int cw, int ch, bool notice, const char *title,
                      const char *text);

// THE PANELS' WORDS (#143): every word the error, fit and newer-console
// panels say, in one table (moy_chrome.c's SAY), whichever tier draws them,
// under docs/os_voice_v1.md: a dead end says what happened and the next move,
// never in red, and the cart's own error text stays exact under it.
enum {
    MOY_SAY_CRASH = 0,          // a raise, on line N when there is one
    MOY_SAY_STUCK = 1,          // the runaway watch ended a frame
    MOY_SAY_FIT = 2,            // a compiled cart too big for what is free
    MOY_SAY_NEWER = 3,          // a cart built for a newer console
    MOY_SAY_NOLOAD = 4,         // a cart whose files will not load
    MOY_SAY_CONSOLE = 5,        // a stopped run that needs the console to go on
    MOY_SAYS = 6,
};
// The panel's title for `say`, naming `line` where it is above 0 (a raise
// and a stuck frame). snprintf's answer.
int moy_chrome_title(char *out, size_t n, int say, int line);
// The title of the panel over a cart's error `text`: STUCK's when the text
// is the runaway watch's (moy_chrome_stuck_text), else CRASH's.
int moy_chrome_crash_title(char *out, size_t n, const char *text, int line);
// The error a frame the runaway watch ended carries, its budget in ms; a Lua
// run's has its `chunk:N:` position before it.
int moy_chrome_stuck_text(char *out, size_t n, uint32_t budget_ms);
// ...and a Python run's whose budget ran out while it waited for a socket.
int moy_chrome_stuck_net(char *out, size_t n, uint32_t budget_ms);
// The fit notice: `title` needs (total, block) bytes where (free, largest)
// are free; total 0 when the need could not be read. Megabytes to one
// decimal, the need rounded up and what is free rounded down, so a refusal
// never reads as a fit.
int moy_chrome_fit_text(char *out, size_t n, const char *title, uint32_t total,
                        uint32_t block, uint32_t free_, uint32_t largest);
// The newer-console notice: `missing`, what this console lacks, comma-separated:
// the imports its table lacks, or the cart's format level (SPEC.md 13).
int moy_chrome_newer_text(char *out, size_t n, const char *missing);
// The stopped run's own two refusals' texts (NOLOAD, CONSOLE).
const char *moy_chrome_say_text(int say);

// The strip.
// The band every other bar starts with: `light` is a light band (a window's
// toolbar under a light theme, or a light theme's bar).
void moy_chrome_strip_band(moy_chrome_list_t *l, int cw, int bar_h, bool light);
// One bar widget's cell (docs/theme_and_shell_2026-11.md §8.2), at (x, y, w, h)
// of its strip and chrome scale `cs` (0: the canvas's own): `menu`, `close`,
// `wifi` (`s` its glyph's kind), `battery`, `clock` (`s` "HH:MM"; on a side
// bar, `across`, two lines in the cell from (x, y)), `title` (`s` cut to the
// cell's 8px columns), `text` (`s`) and `separator`. A horizontal bar's text
// sits on its line, `dy` below the 18-row bar's.
void moy_chrome_strip_cell(moy_chrome_list_t *l, const char *kind, int x, int y, int w, int h,
                           int cs, int dy, const char *s, bool across);

// -- the raster ------------------------------------------------------------------

// Draw `l` into an RGB565 buffer `w` x `h` through `pal` (64 index -> word);
// `fs` is the canvas's font scale for a GLYPH op that names none. An ICON op
// draws nothing here (the bar's icons are the shell's sheet).
void moy_chrome_raster(const moy_chrome_list_t *l, uint16_t *px, int w, int h,
                       const uint16_t *pal, int fs);

// -- the kernel's state --------------------------------------------------------

// The banners a run the kernel drives shows over its frames, the shell's
// copies (runtime/shell/console_notices.py): the system notice on `icon`'s
// tile (the shell's NOTICE_ICONS: a check, a warning, work going on) for
// `ms`, and the badge banner -- `head` over the badge's `name` on its
// `icon`'s tile at the foot of the frame, its shine crossing it over
// MOY_CHROME_BURST_MS, a secret's (`secret`) with confetti -- for `ms`
// (MOY_CHROME_TOAST_MS, widgets.TOAST_MS, its whole run). An `ms` of 0 takes
// either down at once, whatever `now` the next frame passes in.
//
// THE CLOCK. Each is armed with a duration, and its deadline is set here on
// the kernel's clock (moy_chrome_ms), which is the `now` its frames pass in:
// the loop's on a board (mp_hal_ticks_ms is esp_timer's ms). A caller never
// hands over an absolute time of its own clock: a VM's ticks_ms wraps every
// 2^30 ms, this one every 2^32, and a deadline read across the two stood
// wrong once a board had been up 12.4 days. Deadlines compare wrap-safe.
#define MOY_CHROME_TOAST_MS 2600u
#define MOY_CHROME_BURST_MS 420u      // achievements_ui.BURST_MS
uint32_t moy_chrome_ms(void);
// `key`: the title is a key's legend, drawn as its cap beside the icon
// (moy_ui_key_banner), `sub` unused.
void moy_chrome_notice(const char *title, const char *sub, const char *icon, uint32_t ms,
                       bool key);
void moy_chrome_toast_arm(const char *head, const char *name, const char *icon, bool secret,
                          uint32_t ms);
// The notification banner (runtime/system/notifications.py): `head` (the
// posting app) over `name` (its summary) on `icon`'s tile for `ms`; an `ms`
// of 0 takes it down.
void moy_chrome_note(const char *head, const char *name, const char *icon, uint32_t ms);
// Whether canvas pixel (x, y) is on the notification banner as last drawn
// while it is up at `now`: a press there is the console's (moy_play's front
// gives the frame back for it), which opens the notification.
bool moy_chrome_note_at(int32_t x, int32_t y, uint32_t now);
// The front marks such a press (moy_chrome_note_press); the console's next
// frame asks once whether one came (moy_chrome_note_pressed, which clears
// it) and opens the banner's notification.
void moy_chrome_note_press(void);
bool moy_chrome_note_pressed(void);
// What is up at `now`, drawn over the run's RGB565 canvas `px` (`w` x `h`,
// its palette `pal`) in the kernel's look (MOY_UI_LOOK_KERNEL: the theme
// chrome_inks last handed over): the notice by moy_ui_unlock at the top
// centre, the badge banner by moy_ui_badge at the foot, then the
// notification banner by moy_ui_unlock at the top centre; last, while a process holds the microphone, the recording
// indicator (moy_ui_rec) at the top right. False: nothing was.
// Whether moy_chrome_overlay_draw would draw anything at `now`.
bool moy_chrome_overlay_up(uint32_t now);
bool moy_chrome_overlay_draw(uint16_t *px, int w, int h, const uint16_t *pal, uint32_t now);

#endif // MOY_CHROME_H
