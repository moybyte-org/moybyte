// moycore_run: the console a cart runs against, with no VM in it
// (docs/history/kernel_cartpath_2026-10.md §1, the modmoycore.c split).
//
// libmoy's console over buffers its caller holds -- the canvas, the sheet and
// the map -- and the host callbacks libmoy's verbs call: input, time and the
// pointer read from a SNAPSHOT the frame refreshes before the tick, audio
// appended to a QUEUE drained after it, pmem in a C array with a dirty mark,
// the cart's config as a C table, the tile flags copied in. None of it calls
// into a VM, which is what lets one copy serve every tier: modmoycore.c (the
// boards, the browser and the desktop MicroPython) and the host's ctypes
// shims (runtime/host/moyhost_lua.c, runtime/host/moyhost_wasm.c); a run's
// console is its row's (moycore_lua.h), the callbacks reading the current one.
//
// The callbacks take libmoy's `void *user` and read `moycore_run_cur`, the
// run being driven.

#ifndef MOYCORE_RUN_H
#define MOYCORE_RUN_H

#include <stdint.h>

#include "moy.h"

// The snapshot's slots, int32 each.
enum {
    SNAP_BTN = 0,        // held bitmask, any controller (moy_button bit positions)
    SNAP_BTNP,           // pressed-this-tick bitmask, any controller
    SNAP_BTN_P1,         // ...and player 1, for the two-player forms
    SNAP_BTNP_P1,
    SNAP_PLAYERS,        // always >= 1
    SNAP_TIME_MS,        // since the cart started
    SNAP_TOUCH_X,
    SNAP_TOUCH_Y,
    SNAP_TOUCH_DOWN,     // flags: 1 live, 2 held, 4 the press edge; 0 no pointer
    SNAP_TOUCH_MS,       // how long the current press has lasted
    SNAP_KEY,            // the code held now, or 0: key()
    SNAP_KEYP,           // the code pressed since the last tick, or 0: keyp()
    SNAP_TEXTMODE,       // written BY the cart (textmode)
    SNAP_QUIT,           // written BY the cart (quit)
    SNAP_FACE,           // how the run's ui frame draws (moy_ui_run.h's FACE_*)
    SNAP_ROOM_X,         // the rect an app's ui frame lies in, its content_rect()
    SNAP_ROOM_Y,         // (the surface less the host's bars); a W of 0, a game's,
    SNAP_ROOM_W,         // is the whole canvas
    SNAP_ROOM_H,
    SNAP_SLOT,           // touch(1)..touch(4): x, y and SNAP_TOUCH_DOWN's flags, three
                         // words a slot (moy_input.h's CART SLOTS); 0 flags is nil
    SNAP_KEY_EVENT = SNAP_SLOT + 12,    // the frame's key event (moy_input.h's KEY EVENT:
                                        // the code, the modifiers held with it above
                                        // MOY_INPUT_MODS_AT), 0 none: an app's keys
    SNAP_KEY_PRESS,      // the same where it is a press (it differs from the tick before's), else 0
    SNAP_MODS,           // the modifiers held now, every source's (moy_input_mods)
    SNAP_WHEEL_X,        // the frame's wheel notches, every source's (moy_input_wheel):
    SNAP_WHEEL_Y,        // an app's ui frame scrolls the page under the pointer by them
    SNAP_MATCH,          // the ticks of a match simulated, this one among them; 0 outside one
    SNAP_BTN_P0,         // player 0's own held and pressed: btn(name, 0) beside another player
    SNAP_BTNP_P0,
    SNAP_LEN,
};

// The audio queue: [n, (op, a, b, c, d) * n], int32, at most AQ_MAX a tick.
// sfx's row is all four of its arguments: n, chan, offset, length.
enum { AQ_SFX = 0, AQ_MUSIC, AQ_BEEP, AQ_MUSIC_STOP, AQ_SOUND_STOP, AQ_VOLUME };
#define AQ_SLOTS 5
#define AQ_MAX 32

typedef struct {
    moy_console con;
    moy_canvas canvas;
    moy_sheet sheet;
    moy_map map;
    int32_t *snap;              // SNAP_LEN slots, the caller's
    int32_t pmem[256];
    int pmem_dirty;             // moved since the console last read the image
    int pmem_unsaved;           // moved since the run's last save
    int pmem_held;              // its saves wait for the run's end (a path this task does not reach)
    uint32_t pmem_saved_ms;
    char pmem_path[224];        // where the run saves while it plays, or ""
    int32_t *aq;                // the caller's
    int aq_cap;                 // in int32s
    uint8_t flags[MOY_FLAGS];   // SPEC.md 3.5
    char *cfg;                  // "key\0value\0" pairs, or NULL: every key absent
    uint8_t *sheet_own;         // the run's own blank sheet (moycore_run_blank_sheet), or NULL
    uint8_t *map_own;           // the run's own map's cells (moycore_run_own_map), or NULL
    int world;                  // it read its world from its folder (moycore_files_world)
    int cfg_len;
} moycore_run_t;

extern moycore_run_t *moycore_run_cur;

// A monotonic millisecond clock: the elapsed-inside-this-tick term of time().
uint32_t moycore_run_now_ms(void);
// The tick begins: time() counts from here.
void moycore_run_tick_begin(void);
// The ticks begun so far: what a paint image's last draw is stamped with.
uint32_t moycore_run_ticks(void);
// The tick's dt in seconds, the host's injected clock: what the public UI
// API's RUN face hands its pages' motion (moycore_ui_dt_take).
void moycore_run_tick_dt(float dt);
// A monotonic microsecond clock, for the frame's halves.
uint32_t moycore_run_now_us(void);
// The last frame's two halves, _update and _draw, in microseconds: set by the
// runtime that ran it, read by the Player's logic/render split.
void moycore_run_set_split(uint32_t update_us, uint32_t draw_us);
void moycore_run_split(uint32_t *update_us, uint32_t *draw_us);

// `c` made the run the callbacks read, its console over the caller's snapshot
// and audio queue, with libmoy's host callbacks installed. The canvas is the
// caller's to initialise.
void moycore_run_open(moycore_run_t *c, int32_t *snap, int32_t *aq, int aq_cap);
// A sheet shorter than SPEC.md 3.2's 128x256, or a map shorter than its w*h,
// is declined (NULL): libmoy would read past it on every sprite.
void moycore_run_set_sheet(moycore_run_t *c, uint8_t *pix, size_t nbytes);
// A blank sheet of the run's own, in PSRAM (data out of the caller's heap),
// freed at moycore_run_close or when the run adopts the caller's
// (moycore_run_adopt_sheet): 0, or -1 with no memory for it.
int moycore_run_blank_sheet(moycore_run_t *c);
// The caller's sheet `pix` in place of the run's own: what the run drew into
// its own copied into it first, its own freed. Declined (-1) when the run has
// none of its own or `pix` is short.
int moycore_run_adopt_sheet(moycore_run_t *c, uint8_t *pix, size_t nbytes);
void moycore_run_set_map(moycore_run_t *c, uint8_t *cells, size_t nbytes, int w, int h);
// A blank w x h map of the run's own, in PSRAM, freed at moycore_run_close:
// 0 (no map for a size of 0 or past MOYCORE_MAP_MAX cells), or -1 with no
// memory for it.
#define MOYCORE_MAP_MAX (1024u * 1024u)
int moycore_run_own_map(moycore_run_t *c, int w, int h);
// The tile flags, copied; a short blob leaves the rest zero.
void moycore_run_set_flags(moycore_run_t *c, const uint8_t *flags, size_t nbytes);
// Flip `mask`'s bits of tile `n`'s flag byte in the run's table: an edit the
// Editor made while the run plays, laid over what the cart's own fset wrote.
// A tile off the table is ignored.
void moycore_run_flag_xor(moycore_run_t *c, int n, int mask);
// The config table, copied: "key\0value\0" pairs. 0, or -1 when it would not
// allocate (every key then reads absent).
int moycore_run_set_cfg(moycore_run_t *c, const char *blob, size_t len);
// A config value's text, or NULL: what the cart's cfg() reads. Read-only, so
// any thread may ask while the run is open.
const char *moycore_run_cfg(const moycore_run_t *c, const char *key);
// The pmem image out (and whether it moved since the last ask), and in.
int moycore_run_pmem_image(moycore_run_t *c, int32_t *out, int n);
void moycore_run_pmem_load(moycore_run_t *c, const int32_t *in, int n);
// The run's pmem.bin while it plays (moy_save.h, THE SAVER): with a path
// set, moycore_run_pmem_tick hands the image to the saver at most every
// MOYCORE_PMEM_SAVE_MS (widgets.Pmem.SAVE_MS) while it moved, from the frame
// the run ends with -- a run in the kernel's front included, where no console
// frame runs. A path this task does not reach (the VM's own internal mount,
// from the front's task) holds every save after the first try for the run's
// end. moycore_run_pmem_flush saves what moved since the last save now and
// waits out any save of the path in flight: what the run's end, a pause and
// a crash do. 0, or the save's error.
#define MOYCORE_PMEM_SAVE_MS 10000u
int moycore_run_pmem_to(moycore_run_t *c, const char *path);   // 1: it saves itself
void moycore_run_pmem_tick(moycore_run_t *c);
int moycore_run_pmem_flush(moycore_run_t *c);
// What the cart last declared with view(): 1 and its size, or 0.
int moycore_run_view(const moycore_run_t *c, int *w, int *h);
// The config freed; `c` is no longer the current run.
void moycore_run_close(moycore_run_t *c);

// A compiled cart's run opened and closed from C with no VM (modmoycore.c, the
// boards' binding: docs/history/kernel_cartpath_2026-10.md section 5.2). Every
// pointer is the caller's and outlives the run.
struct moy_app_run;
struct moy_play_module;
typedef struct {
    uint16_t *fb;                // the canvas, w x h words
    int w, h;
    const uint16_t *wire;        // the palette's 64 panel words, or NULL
    int32_t *snap;               // SNAP_LEN slots
    int32_t *aq;                 // the audio queue, aq_cap int32s
    int aq_cap;
    const char *cfg;             // "key\0value\0" pairs, or NULL
    size_t cfg_len;
    const struct moy_play_module *m;    // the module this console loads (moy_play.h)
    uint32_t pages;              // the manifest's "memory"
    const char *dir;             // the cart's folder, its world's (moycore_files.h)
    const char *writable;        // the manifest's "writable", NUL-joined, or NULL
    size_t writable_len;
    int swapped, allow_unsigned;
    uint32_t ring;               // the manifest's "audio_ring": `snd`'s depth, 0 the default
    const struct moy_app_run *app;   // the app's run (native/moy_app/moy_app_run.h), or NULL
    const int32_t *layout;       // a responsive app's (w, h, fs) for `_layout`, or NULL
    uint32_t exts;               // the Moybyte extensions it declares (moycore_wasm_ext.h)
} moycore_open_c_t;

int moycore_wasm_open_c(const moycore_open_c_t *o, char *err, size_t n);

// The cart's module opened on the run begun (moycore_wasm.c): main.wasm's
// head, and its sha256 where `o->m` is a compiled module, read from the
// cart's files (moy_play.h, THE COMPILED CART'S FILES); that module loaded,
// and main.wasm on the interpreter instead when this console refuses it
// for anything moy_play_retry retries, before it ran ("A cart survives its
// firmware", native/moy_wasm/README.md). 0, or
// non-zero with the refusal or the trap in `err`. `*cause` says why the run
// is on the interpreter on a console with a compiled tier (moy_play.h's
// MOY_PLAY_INTERP_*), NONE when it is not.
int moycore_wasm_cart(const moycore_open_c_t *o, int *cause, char *err, size_t n);

// Moybyte's extensions a compiled cart may import from, bit i the i-th
// (moycore_wasm_ext.h has their tables, runtime/run/lua_ext.py's WASM_EXTS the
// same names), and the bits of those a manifest's "extensions" JSON list names.
#define MOYCORE_EXT_NAMES "moybyte.scenes", "moybyte.images", "moybyte.prefs", "moybyte.world"
uint32_t moycore_exts_of(const char *v, const char *v_end);
int moycore_wasm_ran(void);
void moycore_close_c(void);
// The VM is going: a run still open closes with it (modmoycore.c).
void moycore_vm_stop(void);

// Moybyte's extension tables by index (moycore_wasm_ext.h), for the browser's
// page, whose adapters wrap each module's rows (native/moy_wasm_web): the
// i-th module's name, NULL past the last, and its rows.
const char *moycore_wasm_ext_module(uint32_t i);
const void *moycore_wasm_ext_rows(uint32_t i, uint32_t *count);

#endif // MOYCORE_RUN_H
