// moy_play_stop: the run the kernel stops the VM for
// (docs/history/kernel_cartpath_2026-10.md section 5), on a board that takes the stop.
//
// THE LEVER is the board's MOY_VM_STOP (its mpconfigboard.h): the S3 boards,
// whose PSRAM a Doom-sized compiled cart needs whole. A board without it (the
// P4s) has no verdict here and keeps the VM for every run (KEEP_LEVER). A
// run that keeps the VM is the loop's foreground all the same where its
// board's compositor takes it (moy_play.h): a Lua run, and a compiled one
// whose frames the compositor shows from the cart's memory.
//
// THE VERDICT (moy_play_stop_verdict, at the launch, the VM up): a VM-free
// game stops the VM only when every clause of moy_play.h's verdict lets it -- its
// route is HOME, no Python owner holds a WiFi lease (the link, a cart's run
// and the media service's run are the kernel's own holders), no update is
// being written, the kernel's present shows its canvas -- and, the policy
// being `need`, its fit check FAILS with the VM up: a compiled cart's
// footprint (moy_wasm_footprint.h, the module this console would load)
// against the free PSRAM it can use (on a board whose big blocks are pages,
// what the heap's pieces give as whole pages: moy_wasm_usable) and its
// largest block, once the caches the load's takes would drop are dropped
// (moy_mem_drop, step by step until it fits), and with what the stop gives
// back (the VM's heap and the serial shell's idle session) it must then fit
// (moy_play_stop_fit). The media service plays on through the stop, so what
// its run holds is not given back: a cart that would fit only with it too is
// KEEP_MEDIA, which the console asks about first. A cart that fits keeps the
// VM with its footprint reserved (moy_mem_need), and one whose load finds no
// room all the same is asked about again (moy_play_stop_again), its fit
// failing: a game the stopped path holds is never refused. `vmstop force` (the dev
// channel's, never a kid's) makes the fit read as failing, so a board where
// the cart fits can still be made to stop.
//
// THE RUN (moy_play_stopped_run), on the VM service task after the stop's
// mp_deinit (native/moy_kernel's moy_kernel_vm_down): the serial shell's idle
// session released (native/moy_sh/moy_sh_board.h), the PSRAM line the gate
// reads, then the load -- the fit checked again against the largest block,
// the module found by name (this console's AOT module, else main.wasm on the
// interpreter, as device/moycore_glue.py's WasmRun finds it), main.wasm's head
// and sha256, the config as cfg() reads it, its world (pmem, map, tile flags
// and scenes, moycore_files.h's THE RUN'S WORLD) -- through moycore's C open
// over buffers held here, the canvas the panel's own back
// buffer -- or, for a cart that declares none (320x240) on a bigger panel, a
// 320x240 canvas of its own, copied centred into the back buffer at each
// present, the panel's touches moved into it. The run is then the loop's foreground (moy_play_front) and the
// kernel's loop steps until it ends: the hold, quit(), a Ctrl-C (SERIAL), the
// dev channel's `end`. A refusal or a raise ends the run with its words on it
// (moy_play_fail) and never holds the VM down: the next VM's console shows
// them on the Player's panel, as it shows a load that failed with the VM up
// (runtime/run/player_pace.py's `reopen_failed`). pmem is written back
// (moycore_run_pmem_flush) and everything is closed before the next VM starts,
// the shell's session made again in its folder last.

#include "moy_platform.h"

#include "py/mpconfig.h"

#if defined(__has_include)
#if defined(MOY_ON_BOARD) && defined(MOY_VM_STOP) && MOY_VM_STOP \
    && defined(MOY_KERNEL_PANEL) && MOY_WASM

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "py/mpstate.h"
#include "py/gc.h"
#include "sdkconfig.h"
#include "esp_heap_caps.h"
#include "moy_kmem.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_cat.h"
#include "moy_chrome.h"
#include "moy_drivers.h"
#include "moy_fs.h"
#include "moy_input.h"
#include "moy_json.h"
#include "moy_lease.h"
#include "moy_loop.h"
#include "moy_pages.h"
#include "moy_play.h"
#include "moy_pmem.h"
#include "moy_tick.h"
#include "moy_vol.h"
#include "moycore_lua.h"
#include "moycore_run.h"
#include "../moy_wasm/moy_wasm_footprint.h"
#include "../moy_wasm/moy_wasm_key.h"

// THE DROPS' step (native/moy_kernel/moy_mem.h); an image without the
// ledger has no caches to drop.
bool moy_mem_drop(size_t total, bool pages);
#pragma weak moy_mem_drop

#if __has_include("../moy_audio/moy_aud.h")
#include "../moy_audio/moy_aud.h"
#define STOP_AUDIO 1
#endif

#if CONFIG_IDF_TARGET_ESP32S3
#define STOP_CHIP "esp32s3"
#elif CONFIG_IDF_TARGET_ESP32P4
#define STOP_CHIP "esp32p4"
#endif

#include "../moy_kernel/moy_screen.h"
// The console's screen this start (moy_screen.h): the board's own, or turned.
#define PANEL_W (moy_kernel_screen_w())
#define PANEL_H (moy_kernel_screen_h())

#define PSRAM_CAPS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
#define MAX_PAGES 16384u            // device/moycore_glue.py's _MAX_PAGES
#define AUDIO_MAX 32                // MoycoreRun.AUDIO_MAX
#define CFG_MAX (16u * 1024u)
#define END_SERIAL 5                // MOY_PLAY_END_SERIAL
#define MOY_SH_CWD_MAX 512          // native/moy_sh's MOY_SH_PATH_MAX

// The kernel's (native/moy_kernel): the heaps line, the serial line out, the
// task watchdog.
void moy_kernel_heaps(const char *tag, const char *when, const char *extra);
// The app's run the stop carries (native/moy_app/moy_app.h), weak: an image
// without native/moy_app has none.
#if __has_include("moy_app.h")
#include "moy_app.h"
#else
const moy_app_run_t *moy_app_stopped(void);
#endif
#pragma weak moy_app_stopped
// The serial shell's idle session (native/moy_sh/moy_sh_board.h's stopped
// run's room), weak: an image without native/moy_sh has none.
#if __has_include("moy_sh_board.h")
#include "moy_sh_board.h"
#else
size_t moy_sh_board_idle_bytes(void);
bool moy_sh_board_release(char *cwd, size_t cap);
#endif
#pragma weak moy_sh_board_idle_bytes
#pragma weak moy_sh_board_release
// The shape the compiled tier's session loads a module file in (modmoy_wasm.c:
// in place from the code area, from its file, relocated), weak: an image
// without the tier sizes every module as relocated.
int moy_wasm_shape_of(const char *path);
#pragma weak moy_wasm_shape_of
// The media service's run (moy_media.h): weak, for an image without it.
#if __has_include("moy_media.h")
#include "moy_media.h"
#else
uint32_t moy_media_pid(void);
#endif
#pragma weak moy_media_pid
#if __has_include("moy_sh_board.h")
#include "moy_sh_board.h"
#else
bool moy_sh_board_restore(const char *cwd);
#endif
#pragma weak moy_sh_board_restore
void moy_kernel_say(const char *line);
void moy_kernel_feed(void);
void moy_kernel_stamp(int part);
bool moy_loop_board_serial(void);
// The updater's state (native/moy_net), where the image has it.
#if !__has_include("moy_ota.h")
typedef struct {                        // moy_ota.h's, field for field
    uint8_t phase;
    uint8_t sink;
    uint32_t dl_done, dl_total;
    uint32_t done, total;
    char err[96];
} moy_ota_state_t;
#endif
#if __has_include("moy_ota.h")
#include "moy_ota.h"
#else
void moy_ota_state(moy_ota_state_t *out);
#endif
#pragma weak moy_ota_state

// The panel's kernel entry points (the board's MOY_KERNEL_PANEL module): its
// C-owned framebuffers, shipped by the board's flush feeder. Strong: a weak
// reference keeps nothing alive through the linker's section collection.
int MOY_KERNEL_PANEL(nfbs)(void);
uint8_t *MOY_KERNEL_PANEL(fbn)(int n);
int MOY_KERNEL_PANEL(kick)(int n);
bool MOY_KERNEL_PANEL(wait)(void);

static bool s_force;

// A cart that declares no canvas draws 320x240.
#define CART_W 320
#define CART_H 240

void moy_play_stop_force(bool on) {
    s_force = on;
}

bool moy_play_stop_forced(void) {
    return s_force;
}

// -- the module a compiled cart loads -------------------------------------------

typedef struct {
    moy_play_module_t f;
    int shape;                  // the load's (moy_wasm_footprint.h's MOY_WASM_SHAPE_*)
    uint32_t pages;
} module_t;

static bool module_of(const moy_cat_entry_t *e, const char *path, module_t *m) {
    if (e->memory.kind != 1 || e->memory.value <= 0
        || !moy_play_cart_module(path, e->main, e->main_n, STOP_CHIP, MOY_WASM_FORMAT_VERSION, &m->f)) {
        return false;
    }
    m->pages = e->memory.value > MAX_PAGES ? MAX_PAGES : (uint32_t)e->memory.value;
    m->shape = m->f.interp ? MOY_WASM_SHAPE_INTERP
               : moy_wasm_shape_of != NULL ? moy_wasm_shape_of(m->f.module) : MOY_WASM_SHAPE_AOT;
    return true;
}

static void footprint(const module_t *m, uint64_t *total, uint64_t *block) {
    moy_wasm_shape_footprint((uint64_t)m->pages * 65536u, m->f.size, m->shape, moy_pages_from(),
                             total, block);
}

// The free PSRAM the load can count on (moy_wasm_usable_free, the Player's
// moy_wasm.usable too): on a board whose big blocks are pages, what the
// heap's pieces give as whole pages.
static size_t usable_free(const module_t *m) {
    return (size_t)moy_wasm_usable_free((uint64_t)m->pages * 65536u, m->f.size, m->shape,
                                        moy_pages_from(), heap_caps_get_free_size(PSRAM_CAPS),
                                        moy_pages_room());
}

// -- the verdict ------------------------------------------------------------------

// The bytes a stop gives back, read with the VM up: the VM's heap areas and
// the serial shell's idle session, which the stopped run releases.
static uint64_t stop_bytes(void) {
    uint64_t held = moy_sh_board_idle_bytes != NULL ? moy_sh_board_idle_bytes() : 0u;
    for (mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL;) {
        held += (uint64_t)(a->gc_pool_end
                           - (a == &MP_STATE_MEM(area) ? a->gc_alloc_table_start : (byte *)a));
        #if MICROPY_GC_SPLIT_HEAP
        a = a->next;
        #else
        a = NULL;
        #endif
    }
    return held;
}

uint64_t moy_play_stop_gives(void) {
    return stop_bytes();
}

uint8_t moy_play_stop_verdict(const moy_cat_entry_t *e, const char *path, uint32_t flags,
                              uint32_t fit[5]) {
    if (!(flags & MOY_PLAY_HOME)) {
        return MOY_PLAY_KEEP_PLACE;
    }
    uint32_t kernel_holders = moy_lease_wifi_bit("link", 4) | moy_lease_wifi_bit("cart", 4)
                              | moy_lease_wifi_bit("media", 5);
    if (moy_lease_wifi_mask() & ~kernel_holders) {
        return MOY_PLAY_KEEP_LEASE;
    }
    if (moy_lease_held(MOY_LEASE_VM) != 0) {
        return MOY_PLAY_KEEP_LEASE;
    }
    if (moy_ota_state != NULL) {
        moy_ota_state_t st;
        moy_ota_state(&st);
        if (st.phase == 1 || st.phase == 3) {       // FETCHING, WRITING
            return MOY_PLAY_KEEP_OTA;
        }
    }
    if (MOY_KERNEL_PANEL(fbn)(0) == NULL || moy_kernel_screen_rot() != 0
        || (e->canvas != 0 && (e->canvas_w != PANEL_W
                               || e->canvas_h != PANEL_H))
        || (e->canvas == 0 && (PANEL_W < CART_W || PANEL_H < CART_H))) {
        return MOY_PLAY_KEEP_FRONT;
    }
    module_t m;
    if (!e->compiled || !module_of(e, path, &m)) {
        return MOY_PLAY_KEEP_FITS;          // no footprint to check: it fits
    }
    uint64_t total, block;
    footprint(&m, &total, &block);
    size_t free_ = usable_free(&m);
    size_t largest = heap_caps_get_largest_free_block(PSRAM_CAPS);
    // What the run takes ahead of its load with the VM up: the cart's audio
    // session (Player._prepare_world) and its frame's scratch (WasmRun).
    uint32_t bpp = moy_play_direct(m.f.main) ? 2u : 1u;
    uint64_t beside = e->canvas != 0 ? MOY_PLAY_FRAME_BYTES(e->canvas_w, e->canvas_h, bpp)
                                     : MOY_PLAY_FRAME_BYTES(CART_W, CART_H, bpp);
    #ifdef STOP_AUDIO
    beside += moy_aud_session_bytes();
    #endif
    // The room the load would find: the caches its takes would drop are
    // dropped first, as the Player's reservation drops them (moy_mem_need),
    // so a session's caches never stop the VM for a cart that fits beside it
    // once they are gone (#389). A dropped cache costs a repaint, which the
    // launch makes anyway.
    bool paged = moy_wasm_wants_pages((uint64_t)m.pages * 65536u, m.f.size, m.shape,
                                      moy_pages_from());
    while ((free_ < total + beside || largest < block) && !s_force && moy_mem_drop != NULL
           && moy_mem_drop((size_t)(total + beside), paged)) {
        free_ = usable_free(&m);
        largest = heap_caps_get_largest_free_block(PSRAM_CAPS);
    }
    uint64_t held = stop_bytes();
    fit[0] = (uint32_t)total;
    fit[1] = (uint32_t)block;
    fit[2] = (uint32_t)free_;
    fit[3] = (uint32_t)largest;
    fit[4] = (uint32_t)held;
    uint64_t media = moy_media_pid != NULL && moy_media_pid() != 0u
                         ? moy_share_held(MOY_SHARE_MEDIA) : 0u;
    return moy_play_stop_hold(total, block, beside, free_, largest, held, media,
                              s_force || (flags & MOY_PLAY_NOROOM));
}

// -- the load ----------------------------------------------------------------------

typedef struct {
    int32_t snap[SNAP_LEN];
    int32_t aq[1 + AQ_SLOTS * AUDIO_MAX];
    uint16_t wire[MOY_PALETTE];
    moy_tick_t tick;
    module_t m;
    char cfg[CFG_MAX];
    size_t cfg_len;
    char writable[512];
    size_t writable_len;
    uint32_t ring;
    uint32_t exts;              // the Moybyte extensions it declares (moycore_run.h)
    char title[48];
    int fps;
    bool compiled;
    bool own;                   // no canvas declared: the run's canvas is `canvas`
    bool ok;
    char err[192];
    int say;                    // the panel's own words (MOY_SAY_*), -1: the run's error
} stop_t;

static stop_t *S;

// What the run needs from its entry, read with the VM down.
static int entry_read(void *ctx, const moy_cat_entry_t *e) {
    const char *path = ctx;
    S->compiled = e->compiled != 0;
    S->own = e->canvas == 0 && (PANEL_W != CART_W || PANEL_H != CART_H);
    if (!S->compiled || !module_of(e, path, &S->m)) {
        return 0;
    }
    S->fps = 0;
    int64_t fps;
    if (e->fps.v != NULL && moy_json_int(e->fps.v, e->fps.e, &fps) == 1 && fps > 0
        && fps <= 240) {
        S->fps = (int)fps;
    }
    if (e->title.v != NULL && *e->title.v == '"') {
        size_t tn = moy_json_strlen(e->title.v, e->title.e);
        if (tn < sizeof(S->title)) {
            moy_json_str(e->title.v, e->title.e, S->title);
            S->title[tn] = 0;
        }
    }
    S->ring = e->audio_ring.kind == 1 && e->audio_ring.value > 0
                  && e->audio_ring.value <= 0xFFFFFFF ? (uint32_t)e->audio_ring.value : 0u;
    S->exts = moycore_exts_of(e->extensions.v, e->extensions.e);
    // "writable": its strings NUL-joined, as Python joined them.
    S->writable_len = 0;
    if (e->writable_ok) {
        moy_json_iter_t it;
        const char *k, *ke, *v, *ve;
        moy_json_iter(&it, e->writable.v, e->writable.e);
        while (moy_json_next(&it, &k, &ke, &v, &ve)) {
            size_t n = moy_json_strlen(v, ve);
            if (S->writable_len + n + 1 >= sizeof(S->writable)) {
                break;
            }
            if (S->writable_len) {
                S->writable[S->writable_len++] = 0;
            }
            moy_json_str(v, ve, S->writable + S->writable_len);
            S->writable_len += n;
        }
    }
    S->ok = true;
    return 0;
}

// The run's pmem saved where it moved since its last save, and the save
// waited out (moycore_run_pmem_flush).
static void pmem_save(void) {
    if (!moycore_RUN.open) {
        return;
    }
    int e = moycore_run_pmem_flush(&moycore_RUN.c);
    if (e != 0) {
        printf("STOP pmem: errno %d\n", e);
    }
}

// -- the kernel's present -----------------------------------------------------------

static int s_back;
// The run's own canvas (S->own) on the panel at (OWN_X, OWN_Y): centred, or
// in the top of a panel taller than wide, where the console plays a game
// (runtime/wm/wm.py's FullscreenStackWM.viewport).
static uint16_t *s_own;
#define OWN_X ((PANEL_W - CART_W) / 2)
#define OWN_Y (PANEL_H > PANEL_W ? 0 : (PANEL_H - CART_H) / 2)

static uint16_t *k_canvas(void *ctx, int *w, int *h) {
    (void)ctx;
    if (s_own != NULL) {
        *w = CART_W;
        *h = CART_H;
        return s_own;
    }
    *w = PANEL_W;
    *h = PANEL_H;
    return (uint16_t *)MOY_KERNEL_PANEL(fbn)(s_back);
}

static void k_present(void *ctx, bool drew) {
    (void)ctx;
    if (!drew) {
        return;
    }
    if (s_own != NULL) {
        uint16_t *fb = (uint16_t *)MOY_KERNEL_PANEL(fbn)(s_back);
        for (int y = 0; y < CART_H; y++) {
            memcpy(fb + (size_t)(OWN_Y + y) * PANEL_W + OWN_X,
                   s_own + (size_t)y * CART_W, CART_W * sizeof(uint16_t));
        }
    }
    MOY_KERNEL_PANEL(kick)(s_back);
    if (MOY_KERNEL_PANEL(nfbs)() > 1) {
        s_back ^= 1;
    }
}

static bool k_map(void *ctx, int32_t *x, int32_t *y) {
    (void)ctx;
    if (s_own != NULL) {
        *x -= OWN_X;
        *y -= OWN_Y;
        return *x >= 0 && *y >= 0 && *x < CART_W && *y < CART_H;
    }
    return *x >= 0 && *y >= 0 && *x < PANEL_W && *y < PANEL_H;
}

// The run's own canvas, and the panel's buffers black around it.
static bool own_open(void) {
    s_own = moy_kalloc((size_t)CART_W * CART_H * sizeof(uint16_t), MOY_LIFE_KEPT,
                       MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (s_own == NULL) {
        return false;
    }
    MOY_KERNEL_PANEL(wait)();
    for (int i = 0; i < MOY_KERNEL_PANEL(nfbs)(); i++) {
        memset(MOY_KERNEL_PANEL(fbn)(i), 0,
               (size_t)PANEL_W * PANEL_H * sizeof(uint16_t));
    }
    return true;
}

static const moy_front_ops_t K_FRONT = { k_canvas, k_present, k_map, NULL };

// The palette's 64 panel words: libmoy's canonical RGB565, byte-swapped
// where the panel's framebuffer holds them high byte first.
static void wire_init(void) {
    moy_canvas c;
    moy_pixel one;
    moy_canvas_init(&c, &one, 1, 1);
    for (int i = 0; i < MOY_PALETTE; i++) {
        uint16_t v = c.wire[i];
        S->wire[i] = MOY_KERNEL_PANEL_SWAP ? (uint16_t)((v >> 8) | (v << 8)) : v;
    }
}

// The load: 0 and the run open, or nonzero with the panel's words in S->err.
static int load(uint32_t run, const char *path, bool *notice) {
    *notice = false;
    S->ok = false;
    if (moy_cat_entry(path, entry_read, NULL, (void *)path) != 0 || !S->ok) {
        snprintf(S->err, sizeof(S->err), "%s", moy_chrome_say_text(MOY_SAY_NOLOAD));
        S->say = MOY_SAY_NOLOAD;
        return 1;
    }
    // The fit again, now the VM is gone, on the largest block: what the load
    // itself needs.
    uint64_t total, block;
    footprint(&S->m, &total, &block);
    size_t free_ = usable_free(&S->m);
    size_t largest = heap_caps_get_largest_free_block(PSRAM_CAPS);
    if (total > free_ || block > largest) {
        // What the usable figure was made of: the heap's free bytes, the
        // whole pages its free blocks hold and the window's longest free run.
        moy_pages_stats_t ps;
        moy_pages_stats(&ps);
        printf("STOP fit: shape=%d need=%u/%u usable=%u free=%u room=%u window=%u/%u "
               "largest=%u\n", S->m.shape, (unsigned)total, (unsigned)block, (unsigned)free_,
               (unsigned)heap_caps_get_free_size(PSRAM_CAPS), (unsigned)moy_pages_room(),
               (unsigned)ps.used, (unsigned)ps.longest, (unsigned)largest);
        moy_chrome_fit_text(S->err, sizeof(S->err), S->title, (uint32_t)total, (uint32_t)block,
                            (uint32_t)free_, (uint32_t)largest);
        *notice = true;
        return 1;
    }
    printf("STOP load: %s shape=%d size=%u pages=%u need=%u/%u\n", S->m.f.module,
           S->m.shape, (unsigned)S->m.f.size, (unsigned)S->m.pages, (unsigned)total,
           (unsigned)block);
    if (S->own && !own_open()) {
        snprintf(S->err, sizeof(S->err), "%s", moy_chrome_say_text(MOY_SAY_NOLOAD));
        S->say = MOY_SAY_NOLOAD;
        return 1;
    }
    S->cfg_len = moy_play_cfg(path, S->cfg, sizeof(S->cfg));
    uint8_t seats[MOY_INPUT_SOURCES];
    S->snap[SNAP_PLAYERS] = moy_input_players(moy_input_kernel(), seats);   // as its init may ask
    int w, h;
    uint16_t *fb = k_canvas(NULL, &w, &h);
    uint32_t flags = moy_play_flags();
    moycore_open_c_t o = {
        .fb = fb, .w = w, .h = h, .wire = S->wire,
        .snap = S->snap, .aq = S->aq, .aq_cap = (int)(sizeof(S->aq) / sizeof(S->aq[0])),
        .cfg = S->cfg_len ? S->cfg : NULL, .cfg_len = S->cfg_len,
        .m = &S->m.f, .pages = S->m.pages, .dir = path,
        .writable = S->writable_len ? S->writable : NULL, .writable_len = S->writable_len,
        .swapped = MOY_KERNEL_PANEL_SWAP, .allow_unsigned = (flags & MOY_PLAY_UNSIGNED) != 0,
        .ring = S->ring,
        .app = moy_app_stopped != NULL ? moy_app_stopped() : NULL,
        .exts = S->exts,
    };
    int rc = moycore_wasm_open_c(&o, S->err, sizeof(S->err));
    if (rc == 0) {
        char p[224];
        snprintf(p, sizeof(p), "%s/" MOY_PMEM_FILE, path);
        moycore_run_pmem_to(&moycore_RUN.c, p);     // saved while it plays too
    }
    (void)run;
    return rc;
}

// The idle serial session goes with the VM (moy_sh_board.h's stopped run's
// room): left in place it would split what the stop gave back. Released
// before anything of the run's is allocated: true when it was, its folder
// then in *cwd (PSRAM; NULL where none could be kept, and the session comes
// back at its home).
static __attribute__((noinline)) bool sh_release(char **cwd) {
    char at[MOY_SH_CWD_MAX];
    *cwd = NULL;
    if (moy_sh_board_release == NULL || !moy_sh_board_release(at, sizeof(at))) {
        return false;
    }
    size_t n = strlen(at) + 1;
    *cwd = moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
    if (*cwd != NULL) {
        memcpy(*cwd, at, n);
    }
    return true;
}

// The released session back in its folder, once the run is closed.
static __attribute__((noinline)) void sh_restore(bool kept, char *cwd) {
    char at[MOY_SH_CWD_MAX];
    snprintf(at, sizeof(at), "%s", cwd != NULL ? cwd : "");
    moy_kfree(cwd);
    if (kept) {
        moy_sh_board_restore(at);
    }
}

static void run_line(const char *what) {
    char line[160];
    snprintf(line, sizeof(line), "STOP %s: %s", what, S->title[0] ? S->title : "cart");
    moy_kernel_say(line);
}

void moy_play_stopped_run(void) {
    uint32_t run = moy_play_current();
    const char *path = moy_play_path();
    if (run == 0u || path == NULL) {
        return;
    }
    char cart[192];
    snprintf(cart, sizeof(cart), "%s", path);
    char *sh_cwd;
    bool sh_kept = sh_release(&sh_cwd);
    // The gate's reading: PSRAM after the stop, before the load, with the
    // whole pages its free blocks hold and the page window's longest free run.
    moy_pages_stats_t ps;
    moy_pages_stats(&ps);
    char pages[64];
    snprintf(pages, sizeof(pages), "room=%u window=%u/%u", (unsigned)moy_pages_room(),
             (unsigned)ps.used, (unsigned)ps.longest);
    moy_kernel_heaps("STOP", "down", pages);
    S = moy_kalloc(sizeof(stop_t), MOY_LIFE_BRIEF, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (S == NULL) {
        moy_play_end(run, MOY_PLAY_END_CRASH);
        sh_restore(sh_kept, sh_cwd);
        return;
    }
    wire_init();
    S->say = -1;
    moy_play_set_down(run);
    s_back = 0;
    moy_play_front_ops(&K_FRONT);
    uint32_t audio = 0;
    #ifdef STOP_AUDIO
    int arc = moy_aud_open(&audio, run, NULL, 0);
    if (arc == MOY_AUD_OK || arc == MOY_AUD_BANK) {
        moy_aud_focus(audio);
    } else {
        audio = 0;
    }
    #endif
    bool notice = false;
    int rc = load(run, cart, &notice);
    if (S->fps > 0 && (moy_play_flags() & MOY_PLAY_PACED)) {
        moy_tick_start(&S->tick, S->fps, true);
    }
    if (rc == 0) {
        moy_play_bind(run, moy_input_kernel(), audio,
                      (moy_play_flags() & MOY_PLAY_PACED) && S->fps > 0 ? &S->tick : NULL);
        rc = moy_play_open(run) == MOY_PLAY_OK && moy_play_front(run) == MOY_PLAY_OK ? 0 : 1;
        if (rc != 0) {
            moy_play_info_t i;
            moy_play_info(run, &i);
            snprintf(S->err, sizeof(S->err), "%s", i.raised ? i.error : "the run would not start");
        }
    }
    if (rc == 0) {
        run_line("running with the VM down");
        while (moy_play_front_live()) {
            moy_loop_step();
        }
        moy_play_info_t i;
        if (moy_play_current() == run && moy_play_info(run, &i) == MOY_PLAY_OK) {
            // The front gave the frame back with the run live: a raise, or what
            // only a console composes. Either ends the run here.
            snprintf(S->err, sizeof(S->err), "%s", i.raised ? i.error
                     : moy_chrome_say_text(MOY_SAY_CONSOLE));
            if (!i.raised) {
                S->say = MOY_SAY_CONSOLE;
            }
            rc = 1;
        }
    }
    if (rc != 0 && moy_play_current() == run) {
        moy_play_fail(run, notice ? MOY_SAY_FIT : S->say, S->err);
        moy_play_end(run, moy_loop_board_serial() ? END_SERIAL : MOY_PLAY_END_CRASH);
        run_line("refused or raised");
        printf("STOP error: %s\n", S->err);
    }
    // The exit's first moment, which the return start is measured from.
    moy_kernel_stamp(0);                // MOY_STAMP_EXIT
    pmem_save();
    moycore_close_c();
    #ifdef STOP_AUDIO
    if (audio) {
        moy_aud_close(audio);
    }
    #endif
    if (moy_play_current() == run) {
        moy_play_end(run, MOY_PLAY_END_MENU);
    }
    moy_play_front_ops(NULL);
    MOY_KERNEL_PANEL(wait)();
    moy_kfree(s_own);
    s_own = NULL;
    moy_kfree(S);
    S = NULL;
    moy_kernel_heaps("STOP", "ended", "");
    sh_restore(sh_kept, sh_cwd);
}

#endif
#endif
