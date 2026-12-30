// The Player (moy_play.h has the contract): a run's verdict, its frame and
// what it reports.

// nanosleep and the pthread watch under the host's -std=c99 (a board's IDF
// declares them itself).
#if !defined(ESP_PLATFORM) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif

#include "moy_platform.h"

#include <stdio.h>
#include <string.h>

#include "moy_cat.h"
#include "moy_crash.h"
#include "moy_input.h"
#if __has_include("moy_tpad.h")
#include "moy_tpad.h"
#else
int moy_tpad_front(moy_input_t *t, const moy_input_sample_t *p, moy_input_contact_t *c, uint8_t nc);
#endif
#pragma weak moy_tpad_front
#include "moy_json.h"
#include "moy_match.h"
#include "moy_chrome.h"
#include "moy_loop.h"
#include "moy_play.h"
#pragma weak moy_play_stop_verdict
// The verdict's reservation (native/moy_kernel/moy_mem.h, THE RUNS): weak, for
// an image without the ledger.
#include "moy_mem.h"
#pragma weak moy_mem_need_end
#pragma weak moy_mem_kind_row
#pragma weak moy_play_interrupt_pending
#include "moy_evq.h"
#pragma weak moy_evq_close
#pragma weak moy_evq_post
#include "moy_rt.h"
#include "moy_tick.h"
#include "moycore_lua.h"
#include "moycore_run.h"
#include "moy_buf.h"
#include "moy_proc.h"
#include "moy_screen_slot.h"

// A native game's frame call and its audio verbs (native/moy_elf/moy_os.h):
// weak, for an image without the native tier.
int moy_os_game_frame(uint32_t pid, uint32_t held, uint32_t pressed, uint32_t ms,
                      uint32_t max_us, const int32_t *in, int n_in);
int moy_os_game_sound(uint32_t pid, int32_t *out, int max);
int moy_os_game_pmem(uint32_t pid, int32_t out[256]);
int moy_os_game_await(uint32_t pid, uint32_t max_us);
#pragma weak moy_os_game_frame
#pragma weak moy_os_game_await
#pragma weak moy_os_game_sound
#pragma weak moy_os_game_pmem
// native/moy_store/moy_save.h's, where the image links the saver.
int moy_save_pmem(const char *path, const int32_t *cells);
#pragma weak moy_save_pmem
#define SAVE_NOT_HERE 19                // MOY_ENODEV: a volume this task does not reach

_Static_assert(MOY_PLAY_UPC == MOY_UPC_CLASSES, "a run's books carry every crossing class");

// The calling task's stack, on a board: FreeRTOS's high-water mark.
#if defined(__has_include)
#ifdef MOY_ON_BOARD
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#endif
#endif

#include "moy_kernel.h"
#pragma weak moy_kernel_feed
#pragma weak moy_kernel_watchdog

// -- the runaway watch (moy_play.h) ----------------------------------------------
//
// The tick's start and budget, written by the run's task around each tick
// and read by the watcher's, under one lock, so a fire can never land on a
// tick after the one that overran: the run's task takes the lock to close
// the tick, and from then the watcher sees no tick.

static struct {
    volatile uint32_t since;        // when the live tick began (ms, never 0); 0: none
    volatile uint32_t budget;       // its budget, ms
    volatile bool fired;            // the watcher ended it
    uint32_t override;              // moy_play_watch_budget's, 0: the slots' rule
    const char *what;               // the stuck words the live tick's run ends with
    bool (*stop)(int stage);        // a guest's: how its VM is stopped (moy_play_watch_guest)
    uint8_t stage;                  // ...the stages fired
    uint32_t taken;                 // ...when its VM had taken the first, at the latest
    uint32_t hold_at;               // ...a wait of the console's own runs since, 0 none
    uint32_t held;                  // ...ms such waits were given back
    bool on;                        // the watcher polls
} W;

static moy_mutex_t s_watch_mu = MOY_MUTEX_INIT;
static void watch_lock(void) {
    moy_mutex_lock(&s_watch_mu);
}
static void watch_unlock(void) {
    moy_mutex_unlock(&s_watch_mu);
}

#if defined(MOY_ON_BOARD)
#include "esp_timer.h"
static esp_timer_handle_t s_watch_timer;
static void watch_cb(void *arg) {
    (void)arg;
    moy_play_watch();
}
// Made once, before the VM's first area on a board (moy_play_reserve).
static void watch_make(void) {
    if (s_watch_timer == NULL) {
        const esp_timer_create_args_t a = { .callback = watch_cb, .name = "moy_watch" };
        if (esp_timer_create(&a, &s_watch_timer) != ESP_OK) {
            s_watch_timer = NULL;
        }
    }
}
static void watch_run(bool on) {
    watch_make();
    if (s_watch_timer == NULL || W.on == on) {
        return;
    }
    W.on = on;
    if (on) {
        esp_timer_start_periodic(s_watch_timer, MOY_PLAY_WATCH_POLL_MS * 1000u);
    } else {
        esp_timer_stop(s_watch_timer);
    }
}
#elif !defined(__EMSCRIPTEN__)
#include <pthread.h>
#include <time.h>
static bool s_watch_thread;
static void *watch_main(void *arg) {
    (void)arg;
    const struct timespec poll = { 0, (long)MOY_PLAY_WATCH_POLL_MS * 1000000L };
    for (;;) {
        nanosleep(&poll, NULL);
        if (W.on) {
            moy_play_watch();
        }
    }
    return NULL;
}
static void watch_make(void) {
}
static void watch_run(bool on) {
    if (on && !s_watch_thread) {
        pthread_t t;
        if (pthread_create(&t, NULL, watch_main, NULL) == 0) {
            pthread_detach(t);
            s_watch_thread = true;
        }
    }
    W.on = on;
}
#else
// The browser's page runs one thread: nothing can watch a tick that never
// returns, and the page's own "not responding" is the floor.
static void watch_make(void) {
}
static void watch_run(bool on) {
    W.on = on;
}
#endif

bool moy_play_watch_over(uint32_t now_ms, uint32_t since, uint32_t budget) {
    return (int32_t)(now_ms - since) >= (int32_t)budget;
}

bool moy_play_watch(void) {
    bool fire = false;
    watch_lock();
    // The clock is read under the lock, as the tick's start is: read before
    // it, a tick begun while the poll waited for the lock started after
    // `now`, and the unsigned difference wrapped past every budget.
    uint32_t now_ms = moycore_run_now_ms();
    if (W.since != 0u && W.stop != NULL) {
        bool waits = W.hold_at != 0u
                     && now_ms - W.hold_at < MOY_PLAY_WATCH_HOLD_MS - W.held;
        if (W.stage == 1u && W.stop(0)) {
            W.taken = now_ms;           // still to be taken: its VM is in a call
        } else if (!waits && W.stage == 0u && moy_play_watch_over(now_ms, W.since, W.budget)) {
            W.stage = 1u;
            W.taken = now_ms;
            fire = W.stop(1);
        } else if (W.stage == 1u && moy_play_watch_over(now_ms, W.taken, MOY_PLAY_WATCH_HARD_MS)) {
            W.stage = 2u;
            fire = W.stop(2);
        }
    } else if (W.since != 0u && !W.fired && moy_play_watch_over(now_ms, W.since, W.budget)) {
        W.fired = fire = true;
        moycore_stuck(W.what != NULL ? W.what : "stuck");
    }
    watch_unlock();
    return fire;
}

void moy_play_watch_budget(uint32_t ms) {
    W.override = ms;
}

// The budget a run's ticks get: MOY_PLAY_STUCK_SLOTS of its pacing slot
// (a paced run's rate, else the console's 30), within the floor and ceiling.
static uint32_t watch_budget_at(uint32_t rate) {
    if (W.override != 0u) {
        return W.override;
    }
    rate = rate != 0u ? rate : 30u;
    uint32_t ms = MOY_PLAY_STUCK_SLOTS * 1000u / rate;
    return ms < MOY_PLAY_STUCK_MIN_MS ? MOY_PLAY_STUCK_MIN_MS
         : ms > MOY_PLAY_STUCK_MAX_MS ? MOY_PLAY_STUCK_MAX_MS : ms;
}

static uint32_t watch_budget(const moy_tick_t *t) {
    return watch_budget_at(t != NULL && t->rate > 0 ? (uint32_t)t->rate : 0u);
}

static void watch_begin_as(uint32_t budget, const char *what, bool (*stop)(int stage)) {
    watch_lock();
    W.stop = stop;
    W.stage = 0u;
    W.hold_at = W.held = 0u;
    uint32_t now = moycore_run_now_ms();
    W.budget = budget;
    W.what = what;
    W.fired = false;
    W.since = now != 0u ? now : 1u;
    watch_unlock();
}

static void watch_begin(uint32_t budget, const char *what) {
    watch_begin_as(budget, what, NULL);
}

// A tick that took this long feeds the task watchdog as it ends: each tick is
// held to its own budget, and two in one frame may pass the timeout together.
#define WATCH_LONG_MS 1000u

static void watch_close(void) {
    uint32_t since = W.since;
    W.since = 0u;
    watch_unlock();
    if (since != 0u && moy_kernel_feed != NULL
        && moy_play_watch_over(moycore_run_now_ms(), since, WATCH_LONG_MS)) {
        moy_kernel_feed();
    }
}

// The tick is over: whether the watcher ended it.
static bool watch_end(void) {
    watch_lock();
    bool fired = W.fired;
    W.fired = false;
    watch_close();
    return fired;
}

#define STACK_EVERY 64u

uint32_t moy_play_stack_free(void) {
#ifdef MOY_ON_BOARD
    return (uint32_t)uxTaskGetStackHighWaterMark(NULL) * (uint32_t)sizeof(StackType_t);
#else
    return MOY_PLAY_NO_STACK;
#endif
}

// The crash record's OPEN id (moy_crash.h's GAME role): the board's kernel
// keeps it; weak, so an image or a host without one arms nothing.
#pragma weak moy_kernel_arm
#pragma weak moy_kernel_arm_pid
// The OS log's current process (moy_log.h): the run's, which its start in
// the running set (moy_play_begin, below) made current before the launch.
// Weak: an image without the log.
#include "moy_log.h"
#pragma weak moy_log_current

#pragma weak moy_log_name

static uint32_t s_named;                // the process the record names by pid (moy_play_ticking)

static void arm(const char *id) {
    if (moy_kernel_arm != NULL) {
        moy_kernel_arm(MOY_ROLE_GAME, id);
    }
}

// The audio sessions, where the image takes moy_audio (the Guition S3, with no
// speaker, does not): a run there is silent, its queue dropped. The host's
// build (runtime/host/moycore.py) has them, its sources side by side.
#if defined(MOY_PLAY_HOST)
#include "moy_aud.h"
#define MOY_PLAY_AUDIO 1
#elif defined(__has_include)
#if __has_include("../moy_audio/moy_aud.h")
#include "../moy_audio/moy_aud.h"
#define MOY_PLAY_AUDIO 1
#endif
#endif

// -- the runtime map's rows ----------------------------------------------------

#ifdef MOY_WITH_LUA
static int lua_open(char *err, size_t n) {
    if (!moycore_RUN.open || moycore_RUN.L == NULL) {
        snprintf(err, n, "no Lua run is open");
        return -1;
    }
    return 0;
}

static const moy_rt_ops_t RT_LUA = { "lua", lua_open, moycore_frame, false };

static int wasm_open(char *err, size_t n) {
    if (!moycore_RUN.open || !moycore_RUN.wasm) {
        snprintf(err, n, "no compiled run is open");
        return -1;
    }
    return 0;
}

static const moy_rt_ops_t RT_WASM = { "wasm", wasm_open, moycore_frame, false };
#endif

static const moy_rt_ops_t RT_PYTHON = { "python", NULL, NULL, true };
// A native module's run (MOY_PLAY_ELF): its game is the Python Player's
// process (runtime/run/elf_run.py), so it has no ops; its frames are the
// console's, or the front's (THE NATIVE GAME IN FRONT, moy_play.h).
static const moy_rt_ops_t RT_ELF = { "elf", NULL, NULL, true };

void moy_play_rows(bool lua, bool wasm, bool python) {
    moy_rt_remove("lua");
    moy_rt_remove("wasm");
    moy_rt_remove("python");
#ifdef MOY_WITH_LUA
    if (lua) {
        moy_rt_add(&RT_LUA);
    }
    if (wasm) {
        moy_rt_add(&RT_WASM);
    }
#else
    (void)lua;
    (void)wasm;
#endif
    if (python) {
        moy_rt_add(&RT_PYTHON);
    }
}

// -- the run -------------------------------------------------------------------

typedef struct {
    uint32_t h;                     // the live run's handle, 0 with none
    uint32_t last;                  // the row's last run's, live or ended
    const moy_rt_ops_t *rt;
    moy_play_info_t info;
    moy_input_t *in;
    uint32_t audio;
    moy_tick_t *tick;
    uint32_t flags;
    uint32_t start_ms;
    int32_t ptr[3];                 // x, y, the touch() flags; the press edge
                                    // (4) kept until a tick reads it
    int32_t slots[MOY_INPUT_SLOT_WORDS];    // touch(1)..touch(4) (moy_input.h, CART SLOTS)
    int32_t face;                   // the console's: how its ui frame draws
    int32_t room[4];                // the console's: an app's ui frame (w 0: the canvas)
    uint32_t upc0[MOY_UPC_CLASSES];
    uint32_t owner;                 // the run's OWNER row (moy_buf.h), or 0
    moycore_run *mc;                // its runtime's row (moycore_lua.h), from its open
    int view;                       // what the cart had declared last frame
    int view_w, view_h;
    uint32_t budget;                // the runaway watch's, for each tick (ms)
    char what[96];                  // the stuck words its ticks end with
    uint32_t pid;                   // its process (moy_log.h's), 0 unknown
    uint32_t proc;                  // its process row (moy_proc.h), 0 none: a VM run's
    bool muted;                     // held aside: its snapshot reads no input
    int32_t keyp;                   // a typed key's press, waiting for a tick to read it
    uint32_t gen;                   // its launch's number: the oldest is ended for a new one
    bool armed;                     // the crash record names this run
    bool reseed;                    // a lockstep frame starts: seed libmoy first
    char path[192];                 // the cart's folder
    // A native game's run (moy_play_program): its process, the frame words
    // its frame messages carry, the console's 64 colours, and the presses,
    // milliseconds and key its next message carries.
    uint32_t prog;
    int32_t prog_in[MOY_PLAY_PROG_IN];
    uint8_t prog_n;
    bool prog_over;                 // its frame call said it ended: the console's to report
    uint16_t prog_wire[64];
    uint32_t prog_pressed, prog_ms;
    int32_t prog_key;
    char prog_pmem[160];            // where its pmem saves while it plays ("": none)
    uint32_t prog_pmem_ms;          // its last save
} run_t;

// THE RUNS ARE ROWS: MOY_PLAY_RUNS of them, each a run's state, allocated
// at the first launch from the kernel's allocator (PSRAM on a board): what the
// S3s count as internal SRAM is the pointer. A handle is the launch's number,
// the row and the tag (gen << 10 | slot << 8 | MOY_PLAY_TAG). `cur` is the
// row launched last, which the stop's path and flags, `current` and the
// front's state read; the crash record names the row that ticked last
// (`armed`): its id and its process.
typedef struct {
    run_t row[MOY_PLAY_RUNS];
    uint32_t gen;                   // the last launch's number
    uint32_t last;                  // the last run launched, live or ended
    uint8_t cur;
    int8_t armed;                   // the row the crash record names, -1: none
} runs_t;

static runs_t *g_runs;
#define R (g_runs->row[g_runs->cur])

static run_t *live(uint32_t run) {
    if (g_runs == NULL || run == 0u) {
        return NULL;
    }
    run_t *r = &g_runs->row[(run >> 8) & (MOY_PLAY_RUNS - 1u)];
    return run == r->h ? r : NULL;
}

const char *moy_play_title(void) {
    const run_t *best = NULL;
    for (uint32_t i = 0; g_runs != NULL && i < MOY_PLAY_RUNS; i++) {
        const run_t *r = &g_runs->row[i];
        if (r->h != 0u && r->info.game && r->info.title[0] && (best == NULL || r->h > best->h)) {
            best = r;
        }
    }
    return best != NULL ? best->info.title : "";
}

static bool runs_make(void *(*alloc)(size_t n)) {
    if (g_runs == NULL) {
        g_runs = alloc(sizeof(runs_t));
        if (g_runs == NULL) {
            return false;
        }
        memset(g_runs, 0, sizeof(runs_t));
        g_runs->armed = -1;
    }
    return true;
}

static bool any_live(void) {
    for (uint32_t i = 0; i < MOY_PLAY_RUNS; i++) {
        if (g_runs->row[i].h != 0u) {
            return true;
        }
    }
    return false;
}

// The crash record names `r` (its id, the GAME role): armed when it ticks
// and it was not the one named.
static void arm_row(run_t *r) {
    int8_t slot = (int8_t)(r - g_runs->row);
    if (r->armed && g_runs->armed != slot) {
        arm(r->info.id);
        if (moy_kernel_arm_pid != NULL) {
            moy_kernel_arm_pid(r->pid);
        }
        g_runs->armed = slot;
        s_named = 0u;
    }
}

void moy_play_ticking(uint32_t pid) {
    if (pid == s_named || pid <= MOY_LOG_SHELL || moy_log_name == NULL) {
        return;
    }
    arm(moy_log_name(pid));
    if (moy_kernel_arm_pid != NULL) {
        moy_kernel_arm_pid(pid);
    }
    s_named = pid;
    if (g_runs != NULL) {
        g_runs->armed = -1;             // a kernel run's next tick names it again
    }
}

typedef struct {
    moy_play_info_t *info;
    bool seen;
    const char *path;
    uint32_t flags;
    const char *main;           // the module the run loads, NULL: the manifest's
} launch_ctx_t;

static const char *const STOP_NAMES[MOY_PLAY_STOP_WHYS] = {
    "stops", "rule", "lever", "fits", "place", "lease", "ota", "front", "big", "media",
};

const char *moy_play_stop_name(uint8_t why) {
    return why < MOY_PLAY_STOP_WHYS ? STOP_NAMES[why] : "?";
}

static int s_cart_start = -1;           // the table bit a cart's start reads, -1 none

void moy_play_cart_start(int bit) {
    s_cart_start = bit >= 0 && bit < 32 ? bit : -1;
}

uint32_t moy_play_cart_mask(uint32_t bits, int buttons) {
    static const uint8_t FROM[5] = {8, 9, 16, 17, 13};     // x y l r select
    uint32_t out = bits & MOY_PLAY_BUTTON_MASK;
    for (int i = 0; i < 5; i++) {
        out |= ((bits >> FROM[i]) & 1u) << (7 + i);
    }
    if (((buttons >> MOY_PLAY_CART_START) & 1) && s_cart_start >= 0) {
        out |= ((bits >> s_cart_start) & 1u) << MOY_PLAY_CART_START;
    }
    return out;
}

#pragma weak moy_kernel_say

static int entry_seen(void *ctx, const moy_cat_entry_t *at) {
    launch_ctx_t *c = ctx;
    c->info->buttons = at->buttons;
    moy_cat_entry_t m = *at;
    if (c->main != NULL) {
        m.main = c->main;
        m.main_n = strlen(c->main);
    }
    const moy_cat_entry_t *e = &m;
    char line[48];
    moy_play_census_line(e, line, sizeof(line));
    char *sp = strchr(line, ' ');
    if (sp != NULL) {
        *sp = 0;
    }
    size_t n = strlen(line);
    if (n >= sizeof(c->info->runtime)) {
        n = sizeof(c->info->runtime) - 1u;
    }
    memcpy(c->info->runtime, line, n);
    c->info->runtime[n] = 0;
    char name[64];
    if (c->flags & (MOY_PLAY_WASM | MOY_PLAY_ELF)) {
        c->info->vm_free = moy_play_vm_free_as(c->path, e, c->flags, &c->info->why, name,
                                               sizeof(name));
        if (c->flags & MOY_PLAY_ELF) {
            snprintf(c->info->runtime, sizeof(c->info->runtime), "elf");
        }
    } else {
        c->info->vm_free = moy_play_vm_free_at(c->path, e, &c->info->why, name, sizeof(name));
    }
    c->info->game = moy_play_is_game(e);
    c->info->title[0] = 0;
    if (e->title.v != NULL && *e->title.v == '"') {
        size_t tn = moy_json_strlen(e->title.v, e->title.e);
        if (tn < sizeof(c->info->title)) {
            moy_json_str(e->title.v, e->title.e, c->info->title);
            c->info->title[tn] = 0;
        }
    }
    // The id the crash record names: the folder's stem (".moy" dropped).
    size_t fn = e->folder_n;
    if (fn > 4 && memcmp(e->folder + fn - 4, ".moy", 4) == 0) {
        fn -= 4;
    }
    if (fn >= sizeof(c->info->id)) {
        fn = sizeof(c->info->id) - 1u;
    }
    memcpy(c->info->id, e->folder, fn);
    c->info->id[fn] = 0;
    // A game its own manifest keeps from the kernel's frame, told in the log
    // its author reads.
    if (c->info->game && name[0] && moy_kernel_say != NULL) {
        char said[192];
        snprintf(said, sizeof(said), "PLAY %s: slower frames, drawn through Python: its %s %s",
                 c->info->id, moy_play_why_name(c->info->why), name);
        moy_kernel_say(said);
    }
    // Whether the VM stops for it: decided here, from the entry, before
    // anything of the cart loads (section 5.2's step 1).
    // A VM-free run is a game's or a compiled app's (rule 2).
    if (!c->info->vm_free) {
        c->info->stop_why = MOY_PLAY_KEEP_RULE;
    } else if (moy_play_stop_verdict == NULL) {
        c->info->stop_why = MOY_PLAY_KEEP_LEVER;
    } else {
        c->info->stop_why = moy_play_stop_verdict(e, c->path, c->flags, c->info->fit);
    }
    c->seen = true;
    return 0;
}

static void need_end(const run_t *r) {
    if (r->info.stop_why == MOY_PLAY_KEEP_FITS && r->info.fit[0] != 0u && moy_mem_need_end != NULL) {
        moy_mem_need_end(moy_mem_kind_row(MOY_MEM_PROCS));
    }
}

typedef struct {
    const run_t *r;
    uint32_t fit[5];
    uint8_t why;
} again_t;

static int again_seen(void *ctx, const moy_cat_entry_t *e) {
    again_t *a = ctx;
    a->why = moy_play_stop_verdict(e, a->r->path, a->r->flags | MOY_PLAY_NOROOM, a->fit);
    return 0;
}

int moy_play_stop_again(uint32_t run, uint8_t *why) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    *why = r->info.stop_why;
    // Only a fit check's answer is asked again, of the run the stop would
    // carry (moy_play_current).
    if (*why != MOY_PLAY_KEEP_FITS || r->info.fit[0] == 0u || moy_play_stop_verdict == NULL
        || r != &R) {
        return MOY_PLAY_OK;
    }
    need_end(r);
    again_t a = { r, {0}, MOY_PLAY_KEEP_FITS };
    if (moy_cat_entry(r->path, again_seen, NULL, &a) == 0
        && (a.why == MOY_PLAY_STOPS || a.why == MOY_PLAY_KEEP_MEDIA)) {
        *why = r->info.stop_why = a.why;
        memcpy(r->info.fit, a.fit, sizeof(r->info.fit));
    }
    return MOY_PLAY_OK;
}

int moy_play_launch(const char *cart, const char *main, const char *caller, uint32_t flags,
                    uint32_t *run) {
    (void)caller;
    if (!runs_make(moy_loop_alloc)) {
        return MOY_PLAY_NOMEM;
    }
    // A free row, else the oldest run's: it ends for this one.
    uint32_t slot = 0, oldest = 0;
    bool found = false;
    for (uint32_t i = 0; i < MOY_PLAY_RUNS; i++) {
        run_t *ri = &g_runs->row[i];
        if (ri->h == 0u) {
            slot = i;
            found = true;
            break;
        }
        if (ri->gen < g_runs->row[oldest].gen) {
            oldest = i;
        }
    }
    if (!found) {
        slot = oldest;
        moy_play_end(g_runs->row[slot].h, MOY_PLAY_END_QUIT);
    }
    g_runs->cur = (uint8_t)slot;
    memset(&R.info, 0, sizeof(R.info));
    R.info.say = -1;
    R.mc = NULL;
    launch_ctx_t c = { &R.info, false, cart, flags, main };
    if (moy_cat_entry(cart, entry_seen, NULL, &c) != 0 || !c.seen) {
        return MOY_PLAY_NOCART;
    }
    const moy_rt_ops_t *rt = (flags & MOY_PLAY_ELF) ? &RT_ELF : moy_rt_get(R.info.runtime);
    if (rt == NULL) {
        need_end(&R);
        return MOY_PLAY_NORT;
    }
    g_runs->gen = g_runs->gen >= 0xFFFFFu ? 1u : g_runs->gen + 1u;
    R.gen = g_runs->gen;
    R.h = R.last = g_runs->last = R.gen << 10 | slot << 8 | MOY_PLAY_TAG;
    R.rt = rt;
    R.in = NULL;
    R.audio = 0;
    R.tick = NULL;
    R.flags = flags;
    snprintf(R.path, sizeof(R.path), "%s", cart);
    R.start_ms = moycore_run_now_ms();
    R.ptr[0] = R.ptr[1] = R.ptr[2] = 0;
    R.keyp = 0;
    memset(R.slots, 0, sizeof(R.slots));
    R.view = 0;
    R.prog = 0;
    R.prog_n = 0;
    R.reseed = false;
    R.muted = false;
    R.pid = moy_log_current != NULL ? moy_log_current() : 0u;
    R.info.stack_open = R.info.stack_frame = MOY_PLAY_NO_STACK;
    R.budget = watch_budget(NULL);
    moy_chrome_stuck_text(R.what, sizeof(R.what), R.budget);
    watch_run(true);
    // Armed before the runtime loads: a fault in the load names the cart.
    R.armed = true;
    arm_row(&R);
    // The run's lifetime in the glass: what its runtime loads -- a Lua run's
    // layer and image pixels -- is on loan to it and goes with it.
    R.owner = 0;
    if (moy_glass_ready() && moy_owner_new(&R.owner, "run", MOY_CLASS_CART) != MOY_GLASS_OK) {
        R.owner = 0;
    }
    moycore_lua_owner(R.owner);
    // A run outside the VM is a process of the table's; its runtime's row
    // takes it next.
    R.proc = 0;
    if (!rt->vm) {
        uint8_t tier = strcmp(R.info.runtime, "wasm") == 0 ? MOY_PROC_WASM : MOY_PROC_LUA;
        if (moy_proc_add(R.pid, tier, R.info.game ? MOY_PROC_GAME : MOY_PROC_APP, R.info.id,
                         R.owner, R.h, &R.proc) != MOY_PROC_OK) {
            R.proc = 0;
        }
    }
    moy_proc_next(R.proc);
    uint32_t frame[MOY_UPC_CLASSES];
    moy_loop_upcalls(frame, R.upc0);
    *run = R.h;
    return MOY_PLAY_OK;
}

int moy_play_bind(uint32_t run, moy_input_t *in, uint32_t audio, moy_tick_t *tick) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    r->in = in;
    r->audio = audio;
    r->tick = tick;
    r->budget = watch_budget(tick);
    moy_chrome_stuck_text(r->what, sizeof(r->what), r->budget);
    return MOY_PLAY_OK;
}

int moy_play_open(uint32_t run) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    if (r->rt->vm) {
        return MOY_PLAY_NEEDS_VM;
    }
    if (r->rt->open(r->info.error, sizeof(r->info.error)) != 0) {
        r->info.raised = true;
        moy_proc_state(r->proc, MOY_PROC_RAISED);
        return MOY_PLAY_RAISED;
    }
    r->mc = moycore_run_row;
    r->view = moycore_run_view(&moycore_RUN.c, &r->view_w, &r->view_h);
    r->info.stack_open = moy_play_stack_free();
    return MOY_PLAY_OK;
}

// The frame's typed-key press, kept until a tick reads it: a paced run has
// frames with none.
static void take_press(run_t *r) {
    int32_t k = r->in != NULL ? moy_input_key_press(r->in) : 0;
    if (k != 0) {
        r->keyp = k;
    }
}

int moy_play_input(uint32_t run, const moy_play_in_t *in) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    moy_input_cart_pointer(r->ptr, in->x, in->y, in->touch);
    r->face = in->face;
    memcpy(r->room, in->room, sizeof(r->room));
    take_press(r);
    return MOY_PLAY_OK;
}

int moy_play_contacts(uint32_t run, const moy_input_contact_t *c, uint8_t n) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    if (r->mc != NULL) {
        moy_input_slots_frame(r->slots, c, n, r->mc->c.canvas.w, r->mc->c.canvas.h);
    }
    return MOY_PLAY_OK;
}

// touch(1)..touch(4) into the snapshot: x, y and the flags of each slot, nil
// while the run is held aside.
static void refresh_slots(const run_t *r, int32_t *s) {
    for (uint32_t k = 0; k < MOY_INPUT_SLOTS; k++) {
        const int32_t *w = r->slots + k * 4u;
        s[SNAP_SLOT + k * 3u] = w[1];
        s[SNAP_SLOT + k * 3u + 1u] = w[2];
        s[SNAP_SLOT + k * 3u + 2u] = r->muted ? 0 : w[3];
    }
}

// An app's keys into the snapshot: the frame's key event, the same where it
// differs from the tick before's (its press), and the modifiers held now
// (lua_ext.snap_shared's THE KEYS).
static void refresh_keys(int32_t *s, int32_t ev, int32_t mods) {
    s[SNAP_KEY_PRESS] = ev != s[SNAP_KEY_EVENT] ? ev : 0;
    s[SNAP_KEY_EVENT] = ev;
    s[SNAP_MODS] = mods;
}

// The snapshot the tick reads (moycore_run.h's slots), from the run's input
// table: the union of every source (libmoy's seven buttons are the table's
// first seven bits), each player's own, the last typed key and an app's keys,
// the pointer the console published and the cart's clock, how its ui frame
// draws and the rect an app's ui frame lies in.
static void refresh(run_t *r, int32_t *s) {
    s[SNAP_FACE] = r->face;
    s[SNAP_ROOM_X] = r->room[0];
    s[SNAP_ROOM_Y] = r->room[1];
    s[SNAP_ROOM_W] = r->room[2];
    s[SNAP_ROOM_H] = r->room[3];
    moy_match_t *m = moy_match_kernel();
    if (m != NULL && m->s.live) {
        // A match: the session's two global players, as its last advance
        // applied them -- the same truth on both consoles.
        s[SNAP_BTN] = s[SNAP_BTN_P0] = m->s.held[0];
        s[SNAP_BTNP] = s[SNAP_BTNP_P0] = m->s.pressed[0];
        s[SNAP_BTN_P1] = m->s.held[1];
        s[SNAP_BTNP_P1] = m->s.pressed[1];
        s[SNAP_PLAYERS] = 2;
        s[SNAP_KEY] = s[SNAP_KEYP] = 0;
        refresh_keys(s, 0, 0);
        s[SNAP_WHEEL_X] = s[SNAP_WHEEL_Y] = 0;
        s[SNAP_TOUCH_X] = s[SNAP_TOUCH_Y] = s[SNAP_TOUCH_DOWN] = s[SNAP_TOUCH_MS] = 0;
        for (uint32_t k = 0; k < MOY_INPUT_SLOTS; k++) {
            s[SNAP_SLOT + k * 3u + 2u] = 0;     // nor contacts: only buttons cross
        }
        // time() is the match's clock: two consoles' wall clocks are two worlds.
        s[SNAP_TIME_MS] = moy_lockstep_ms(m, m->s.frame);
        s[SNAP_MATCH] = m->s.frame;
        return;
    }
    s[SNAP_MATCH] = 0;
    uint32_t held = 0, pressed = 0, h0 = 0, p0 = 0, h1 = 0, p1 = 0;
    uint8_t slots[MOY_INPUT_SOURCES];
    uint8_t n = 1;
    s[SNAP_KEY] = 0;
    int32_t ev = 0, mods = 0, wx = 0, wy = 0;
    if (r->in != NULL && !r->muted) {
        moy_input_masks(r->in, MOY_INPUT_UNION, &held, &pressed);
        n = moy_input_players(r->in, slots);
        moy_input_masks(r->in, 0, &h0, &p0);
        if (n > 1) {
            moy_input_masks(r->in, 1, &h1, &p1);
        }
        s[SNAP_KEY] = moy_input_last_key(r->in);
        ev = moy_input_key_event(r->in);
        mods = moy_input_mods(r->in);
        moy_input_wheel(r->in, &wx, &wy);
    }
    s[SNAP_KEYP] = r->muted ? 0 : r->keyp;
    refresh_keys(s, ev, mods);
    s[SNAP_WHEEL_X] = wx;
    s[SNAP_WHEEL_Y] = wy;
    s[SNAP_BTN] = (int32_t)moy_play_cart_mask(held, r->info.buttons);
    s[SNAP_BTNP] = (int32_t)moy_play_cart_mask(pressed, r->info.buttons);
    s[SNAP_BTN_P0] = (int32_t)moy_play_cart_mask(h0, r->info.buttons);
    s[SNAP_BTNP_P0] = (int32_t)moy_play_cart_mask(p0, r->info.buttons);
    s[SNAP_BTN_P1] = (int32_t)moy_play_cart_mask(h1, r->info.buttons);
    s[SNAP_BTNP_P1] = (int32_t)moy_play_cart_mask(p1, r->info.buttons);
    s[SNAP_PLAYERS] = n < 1 ? 1 : n;
    s[SNAP_TOUCH_X] = r->muted ? 0 : r->ptr[0];
    s[SNAP_TOUCH_Y] = r->muted ? 0 : r->ptr[1];
    s[SNAP_TOUCH_DOWN] = r->muted ? 0 : r->ptr[2];
    s[SNAP_TOUCH_MS] = 0;
    refresh_slots(r, s);
    s[SNAP_TIME_MS] = (int32_t)(moycore_run_now_ms() - r->start_ms);
}

// One audio verb (a row of moycore_run.h's queue: an AQ_* op and its words)
// into the run's session; a session that is gone is let go (STALE): false.
static bool aud_op(run_t *r, const int32_t *q) {
#ifndef MOY_PLAY_AUDIO
    (void)r;
    (void)q;
    return true;
#else
    if (r->audio == 0u) {
        return false;
    }
    int rc = 0;
    int32_t a = q[1], b = q[2];
    switch (q[0]) {
        case AQ_SFX: rc = moy_aud_sfx(r->audio, a, b, q[3], q[4]); break;
        case AQ_MUSIC: rc = moy_aud_music(r->audio, a, b != 0); break;
        case AQ_BEEP:
            if (a > 0 && b > 0) {
                rc = moy_aud_beep(r->audio, (float)a, (float)b / 1000.0f);
            }
            break;
        case AQ_MUSIC_STOP: rc = moy_aud_music_stop(r->audio); break;
        case AQ_SOUND_STOP: rc = moy_aud_stop(r->audio, a < 0 ? -1 : a); break;
        case AQ_VOLUME: rc = moy_aud_level(r->audio, a); break;
        default: break;
    }
    if (rc == MOY_AUD_STALE) {
        r->audio = 0;
        return false;
    }
    return true;
#endif
}

uint32_t moy_play_watch_guest(int rate, bool (*stop)(int stage)) {
    if (W.since != 0u) {
        return 0u;                      // inside another tick, which is watched
    }
    uint32_t budget;
    if (rate < 0) {
        budget = W.override != 0u ? W.override : moy_play_watch_open_ms();
        if (moy_kernel_feed != NULL) {
            moy_kernel_feed();          // its load before it is over
        }
    } else {
        budget = watch_budget_at((uint32_t)rate);
    }
    watch_run(true);
    watch_begin_as(budget, NULL, stop);
    return budget;
}

int moy_play_watch_guest_end(void) {
    watch_lock();
    int stage = W.stage;
    W.stop = NULL;
    watch_close();
    return stage;
}

void moy_play_watch_hold(bool on) {
    watch_lock();
    uint32_t now = moycore_run_now_ms();
    if (on) {
        W.hold_at = W.since != 0u ? (now != 0u ? now : 1u) : 0u;
    } else if (W.hold_at != 0u) {
        uint32_t ms = now - W.hold_at, room = MOY_PLAY_WATCH_HOLD_MS - W.held;
        ms = ms < room ? ms : room;
        W.held += ms;
        W.since += ms;
        W.hold_at = 0u;
    }
    watch_unlock();
}

static char s_open_what[96];

uint32_t moy_play_watch_open_ms(void) {
    uint32_t timeout = 0, gap, frames;
    if (moy_kernel_watchdog == NULL || !moy_kernel_watchdog(&timeout, &gap, &frames, false)
            || timeout <= 2u * MOY_PLAY_OPEN_SPARE_MS) {
        return MOY_PLAY_OPEN_MS;
    }
    return timeout - MOY_PLAY_OPEN_SPARE_MS;
}

void moy_play_watch_open(void) {
    uint32_t budget = W.override != 0u ? W.override : moy_play_watch_open_ms();
    moy_chrome_stuck_text(s_open_what, sizeof(s_open_what), budget);
    // The load before them is over: their budget is the whole of the task
    // watchdog's, less the spare.
    if (moy_kernel_feed != NULL) {
        moy_kernel_feed();
    }
    watch_run(true);
    watch_begin(budget, s_open_what);
}

bool moy_play_watch_shut(char *err, size_t n) {
    bool fired = watch_end();
    watch_run(g_runs != NULL && any_live());
    if (fired) {
        snprintf(err, n, "%s", s_open_what);
    }
    return fired;
}

// The tick's audio, in its order, into the run's session. A session that is
// gone answers STALE, and the rest of the queue is dropped with it.
static void drain(run_t *r, int32_t *aq) {
    int n = aq[0];
    aq[0] = 0;
    for (int i = 0; i < n; i++) {
        const int32_t *q = aq + 1 + i * AQ_SLOTS;
        if (!aud_op(r, q)) {
            return;
        }
    }
}

// A tick the runaway watch ended: the run raised, with the stuck words. A
// Lua run's own raise carries them after the line it was on; a compiled
// cart's says it was terminated, and a tick that came back as the watch
// fired had run past its budget all the same.
static void stuck(run_t *r, bool raised) {
    moycore_lua_unstuck();
    if (!raised || strstr(r->info.error, r->what) == NULL) {
        size_t n = strnlen(r->what, sizeof(r->what));
        if (n >= sizeof(r->info.error)) {
            n = sizeof(r->info.error) - 1u;
        }
        memcpy(r->info.error, r->what, n);     // two fields of one row: no snprintf
        r->info.error[n] = 0;
    }
    r->info.raised = true;
    moy_proc_state(r->proc, MOY_PROC_RAISED);
    r->info.stuck = true;
    if (moy_kernel_say != NULL) {
        char line[240];
        snprintf(line, sizeof(line), "PLAY stuck: %s: %s", r->info.id, r->info.error);
        moy_kernel_say(line);
    }
}

int moy_play_frame(uint32_t run, uint8_t ticks, float dt, bool render, uint32_t *out) {
    run_t *r = live(run);
    *out = 0;
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    if (r->info.ended) {
        return MOY_PLAY_ENDED;
    }
    if (r->rt->vm) {
        return MOY_PLAY_NEEDS_VM;
    }
    if (r->info.raised) {
        return MOY_PLAY_RAISED;         // its runtime is broken: report, never rerun
    }
    moycore_run_use(r->mc);             // its own row, whichever was current
    arm_row(r);
    int32_t *snap = moycore_RUN.c.snap;
    int32_t *aq = moycore_RUN.c.aq;
    moy_match_t *lm = moy_match_kernel();
    if (lm != NULL && lm->s.live) {
        // A match's dt is the C float of its tick on every path: a dt that
        // crossed a VM (REPR_C's 30-bit float, the console path) is not
        // the bits the kernel's front frame hands the other console.
        dt = 1.0f / (float)moy_lockstep_hz_at(lm, lm->s.frame - 1);
    }
    take_press(r);
    for (uint8_t i = 0; i < ticks; i++) {
        if ((r->flags & MOY_PLAY_PACED) && r->in != NULL) {
            moy_input_tick_edges(r->in);
        }
        if (snap != NULL) {
            refresh(r, snap);
        }
        r->ptr[2] &= ~4;                // one tick reads one press edge
        r->keyp = 0;
        moy_input_slots_tick(r->slots);
        if (r->reseed) {
            moy_match_t *mm = moy_match_kernel();
            if (mm != NULL && mm->s.live) {
                moy_srand(&moycore_RUN.c.con, mm->s.frame_seed);
            }
            r->reseed = false;
        }
        bool draw = render && i + 1u == ticks;
        watch_begin(r->budget, r->what);
        int rc = r->rt->frame(dt, draw, r->info.error, sizeof(r->info.error));
        if (watch_end()) {
            stuck(r, rc != 0);
            return MOY_PLAY_RAISED;
        }
        if (rc != 0) {
            r->info.raised = true;
            moy_proc_state(r->proc, MOY_PROC_RAISED);
            return MOY_PLAY_RAISED;
        }
        r->info.ticks++;
        if (r->tick != NULL) {
            uint32_t upd = 0, drw = 0;
            moycore_run_split(&upd, &drw);
            moy_tick_note(r->tick, (moy_tick_real_t)upd / (moy_tick_real_t)1000000);
        }
        if (aq != NULL && aq[0] > 0) {
            drain(r, aq);
        }
        if (snap != NULL && snap[SNAP_QUIT]) {
            snap[SNAP_QUIT] = 0;
            *out |= MOY_PLAY_QUIT;
            break;
        }
    }
    // The reading walks the task's stack from its far end to the first byte
    // ever written (FreeRTOS's fill check), the most of a light frame's cost:
    // taken at the first frame and every STACK_EVERY after. The mark is the
    // task's lifetime minimum, so a frame between readings that went deeper
    // shows at the next.
    if (r->info.frames++ % STACK_EVERY == 0u) {
        r->info.stack_frame = moy_play_stack_free();
    }
    int w = 0, h = 0;
    int v = moycore_run_view(&moycore_RUN.c, &w, &h);
    if (v != r->view || (v && (w != r->view_w || h != r->view_h))) {
        r->view = v;
        r->view_w = w;
        r->view_h = h;
        *out |= MOY_PLAY_VIEW;
    }
    return MOY_PLAY_OK;
}

int moy_play_pmem_off(uint32_t run) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    r->prog_pmem[0] = 0;
    return MOY_PLAY_OK;
}

int moy_play_mute(uint32_t run, bool on) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    r->muted = on;
    return MOY_PLAY_OK;
}

int moy_play_hold(uint32_t run, uint32_t ms) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    r->start_ms += ms;
    r->ptr[2] = 0;                      // a tap from before the pause is not the game's,
    r->keyp = 0;                        // nor a key's press
    return MOY_PLAY_OK;
}

int moy_play_fail(uint32_t run, int say, const char *text) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    if (text != NULL && text != r->info.error) {
        snprintf(r->info.error, sizeof(r->info.error), "%s", text);
    }
    r->info.raised = true;
    r->info.say = (int8_t)say;
    return MOY_PLAY_OK;
}

int moy_play_end(uint32_t run, int why) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    r->info.ended = true;
    r->info.end_why = (uint8_t)why;
    need_end(r);
    uint32_t frame[MOY_UPC_CLASSES], total[MOY_UPC_CLASSES];
    moy_loop_upcalls(frame, total);
    for (int i = 0; i < MOY_UPC_CLASSES; i++) {
        r->info.upcalls[i] = total[i] - r->upc0[i];
    }
    r->h = 0;
    watch_run(any_live());
    if (g_runs->armed == (int8_t)(r - g_runs->row)) {
        arm("");                        // the board survived the run
        g_runs->armed = -1;
    }
    r->armed = false;
    if (r == &R) {
        // `cur` moves to the newest run still live, if any.
        uint32_t best = g_runs->cur;
        for (uint32_t i = 0; i < MOY_PLAY_RUNS; i++) {
            run_t *ri = &g_runs->row[i];
            if (ri->h != 0u && (g_runs->row[best].h == 0u || ri->gen > g_runs->row[best].gen)) {
                best = i;
            }
        }
        g_runs->cur = (uint8_t)best;
    }
    // The runtime's close came first: the process row and its copy of the
    // grant go before the console ends the grant.
    if (r->proc != 0u) {
        moy_proc_end(r->proc, r->info.raised ? 1 : 0);
        r->proc = 0;
    }
    if (r->owner != 0u) {
        moycore_lua_owner_ends(r->owner);   // the prediction before the layers
        moy_owner_end(r->owner);        // any loan the runtime's close left
        r->owner = 0;
    }
    moycore_lua_owner(0);
    return MOY_PLAY_OK;
}

bool moy_play_lock_seed(uint32_t *seed) {
    moy_match_t *m = moy_match_kernel();
    if (m == NULL || !m->s.live) {
        return false;
    }
    *seed = m->s.frame_seed ? m->s.frame_seed : 1u;
    return true;
}

// The rows of the game's own the frame about to be simulated carries, player
// 0's first: a Lua run hears each as its tick starts, any other run's process
// as the message `moy_menu` its game reads before the tick's frame.
static void hear_rows(const run_t *r, const moy_lockstep_t *s) {
    for (int i = 0; i < 2; i++) {
        if (s->choice[i] == 0u) {
            continue;
        }
        if (r->mc != NULL && r->mc->L != NULL) {
            moycore_lua_menu(r->mc, s->choice[i]);
        } else if (r->pid != 0u && moy_evq_post != NULL) {
            char arg[8];
            int n = snprintf(arg, sizeof(arg), "[%d]", s->choice[i]);
            moy_evq_post(r->pid, 0u, "moy_menu", arg, (size_t)n);
        }
    }
}

bool moy_play_lockstep(uint32_t run, uint32_t now, uint8_t *ticks) {
    *ticks = 0;
    run_t *r = live(run);
    moy_match_t *m = moy_match_kernel();
    if (r == NULL || m == NULL || !m->s.live) {
        return false;
    }
    // The radio drained BEFORE the tick looks for the peer's input: the
    // tail's drain left it up to a frame stale (8.0% -> 6.4% stalled ticks
    // at DELAY=2 from this alone, on glass).
    moy_match_drain_input(m, now, MOY_MATCH_DRAIN_MAX);
    // Every advance and every resend is a broadcast: a stalled tick's retry
    // and the resend between ticks wait out MOY_MATCH_LOCK_MS (the gate).
    bool due = moy_lockstep_due(m, now);
    if (!moy_lockstep_gate(m, now, due)) {
        return true;
    }
    if (due || m->s.waiting) {
        // A stalled tick retries every loop frame: the missing input usually
        // lands a few ms after it was first needed.
        uint32_t held = 0, pressed = 0;
        if (r->in != NULL) {
            moy_input_masks(r->in, MOY_INPUT_UNION, &held, &pressed);
        }
        int32_t tree[2];
        if (moycore_lua_tree(tree)) {
            moy_lockstep_tree(m, tree[0], (uint32_t)tree[1]);
        }
        if (moy_lockstep_world_due(m)) {
            moy_lockstep_world(m, m->s.frame, moycore_lua_digest());
        }
        if (moy_lockstep_advance(m, (uint16_t)moy_play_cart_mask(held, r->info.buttons), now,
                                 true) == 1) {
            *ticks = 1;
            r->reseed = true;
            hear_rows(r, &m->s);
        }
    } else {
        // Between ticks: no simulation, but the newest input goes out again
        // (the radio's ack lies; more copies serve a stalled peer sooner).
        moy_lockstep_resend(m);
    }
    return true;
}

const char *moy_play_path(void) {
    return g_runs != NULL && R.h != 0u ? R.path : NULL;
}

uint32_t moy_play_flags(void) {
    return g_runs != NULL ? R.flags : 0u;
}

void moy_play_set_down(uint32_t run) {
    run_t *r = live(run);
    if (r != NULL) {
        r->info.vm_down = true;
    }
}

uint32_t moy_play_current(void) {
    return g_runs != NULL ? R.h : 0u;
}

uint32_t moy_play_last(void) {
    return g_runs != NULL ? g_runs->last : 0u;
}

uint32_t moy_play_run_at(uint32_t slot) {
    return g_runs != NULL && slot < MOY_PLAY_RUNS ? g_runs->row[slot].h : 0u;
}

uint32_t moy_play_proc(uint32_t run) {
    run_t *r = live(run);
    return r != NULL ? r->proc : 0u;
}

uint32_t moy_play_runs(void) {
    uint32_t n = 0;
    for (uint32_t i = 0; g_runs != NULL && i < MOY_PLAY_RUNS; i++) {
        n += g_runs->row[i].h != 0u;
    }
    return n;
}

int moy_play_info(uint32_t run, moy_play_info_t *out) {
    if (g_runs == NULL || run == 0u) {
        return MOY_PLAY_STALE;
    }
    run_t *r = &g_runs->row[(run >> 8) & (MOY_PLAY_RUNS - 1u)];
    if (run != r->last) {
        return MOY_PLAY_STALE;
    }
    *out = r->info;
    if (!r->info.ended) {
        uint32_t frame[MOY_UPC_CLASSES], total[MOY_UPC_CLASSES];
        moy_loop_upcalls(frame, total);
        for (int i = 0; i < MOY_UPC_CLASSES; i++) {
            out->upcalls[i] = total[i] - r->upc0[i];
        }
    }
    return MOY_PLAY_OK;
}

// Whether a VM runs (moy_loop.c): weak, for a build of the Player without
// the loop (the host's), where one always does.
#pragma weak moy_loop_vm
// The compiled run's frame hand-off (moycore_lua.h): weak, for an image whose
// moycore runs no compiled cart.
#pragma weak moycore_wasm_owed
#pragma weak moycore_wasm_presented
#pragma weak moycore_wasm_settle

// -- the run in front ------------------------------------------------------------

static struct {
    const moy_front_ops_t *ops;
    uint32_t run;
    bool live;
    bool back;                          // the console asked for the frame (moy_play_front_back)
} F;

void moy_play_reserve(void *(*alloc)(size_t n)) {
    runs_make(alloc);
    watch_make();
}

void moy_play_front_ops(const moy_front_ops_t *ops) {
    F.ops = ops;
}

bool moy_play_front_live(void) {
    return F.live && live(F.run) != NULL;
}

bool moy_play_front_back(void) {
    F.back = moy_play_front_live();
    return F.back;
}

// -- the native game in front --------------------------------------------------------

// moy_os.h's frame words and sound queue (MOY_OS_FRAME_IN_*, MOY_OS_SOUND_MAX).
enum { IN_X = 0, IN_Y = 1, IN_PTR = 2, IN_KEY = 3, IN_SWAP = 5, IN_REP = 13, IN_KEYREP = 14 };
#define PROG_SOUNDS 32
#define PROG_WAIT_US 50000u             // elf_run.py's WAIT_US_MAX
#define PROG_ENDED (-4)                 // moy_os.h's MOY_OS_ENDED

int moy_play_program(uint32_t run, uint32_t pid, const int32_t *in, int n,
                     const uint16_t *wire64, const char *pmem) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    if (pid == 0u || r->info.why != MOY_PLAY_WHY_NATIVE || moy_os_game_frame == NULL) {
        return MOY_PLAY_NORT;
    }
    if (n > MOY_PLAY_PROG_IN) {
        n = MOY_PLAY_PROG_IN;
    }
    memset(r->prog_in, 0, sizeof(r->prog_in));
    if (in != NULL && n > 0) {
        memcpy(r->prog_in, in, (size_t)n * sizeof(int32_t));
    }
    r->prog_n = (uint8_t)(n > 0 ? n : 0);
    memset(r->prog_wire, 0, sizeof(r->prog_wire));
    if (wire64 != NULL) {
        memcpy(r->prog_wire, wire64, sizeof(r->prog_wire));
    }
    r->prog_pressed = r->prog_ms = 0;
    r->prog_key = 0;
    snprintf(r->prog_pmem, sizeof(r->prog_pmem), "%s",
             pmem != NULL && strlen(pmem) < sizeof(r->prog_pmem) ? pmem : "");
    r->prog_pmem_ms = 0;
    r->prog_over = false;
    r->prog = pid;
    return MOY_PLAY_OK;
}

// The game's screen: w x h, its frame's kind the frame call's.
static const uint8_t *prog_screen(const run_t *r, int *w, int *h) {
    int depth = 0;
    return moy_screen_slot_pixels(r->prog, w, h, &depth);
}

// The game's frame written into the front's canvas (the console's composite,
// or a banner over it, reads it there).
static void prog_settle(run_t *r) {
    int w = 0, h = 0;
    uint16_t *px = F.ops->canvas(F.ops->ctx, &w, &h);
    if (px != NULL) {
        if (F.ops->cover != NULL) {
            px = F.ops->cover(F.ops->ctx);
        }
        moy_screen_slot_wire(r->prog, px, w, r->prog_wire, r->prog_in[IN_SWAP] != 0);
    }
}

// The rows of the canvas the glass shows for the run's declared view, as
// the board's front was bound for it: false when it was bound for another,
// or composes none and the run declares one.
static bool front_view(const run_t *r, int h, int *sy, int *vh) {
    *sy = 0;
    *vh = h;
    if (F.ops->view == NULL) {
        return !r->view;
    }
    return F.ops->view(F.ops->ctx, r->view ? r->view_w : 0, r->view ? r->view_h : 0,
                       sy, vh);
}

int moy_play_front(uint32_t run) {
    run_t *r = live(run);
    if (r == NULL) {
        return MOY_PLAY_STALE;
    }
    if (r->prog != 0u) {
        // A native game: its frames are its screen's (moy_screen_slot.h),
        // which only a front the canvas of that size presents takes, and
        // never a match's (only a Lua or compiled run steps lockstep).
        moy_match_t *m = moy_match_kernel();
        int w = 0, h = 0, sw = 0, sh = 0;
        if (F.ops == NULL || r->in == NULL || !r->info.game || r->info.raised || r->prog_over
                || (m != NULL && m->s.live) || prog_screen(r, &sw, &sh) == NULL
                || F.ops->canvas(F.ops->ctx, &w, &h) == NULL || w != sw || h != sh) {
            return MOY_PLAY_NORT;
        }
        F.run = run;
        F.live = true;
        F.back = false;
        // Its presents lend their pixels from here (moy_screen_slot.h's
        // THE LEND): the board shows a frame from where it lies, as a
        // compiled cart's from its memory, and fences it as that does.
        moy_screen_slot_glass(r->prog, F.ops->frame_sized != NULL ? F.ops->sized_s16 : 0);
        moy_screen_slot_reads(r->prog, F.ops->frame_held != NULL ? F.ops->held_done : NULL,
                              F.ops->ctx);
        moy_screen_slot_lend(r->prog, F.ops->frame != NULL);
        return MOY_PLAY_OK;
    }
    moycore_run_use(r->mc);
    // A Lua run: its frame is the console's canvas. A compiled cart's is its
    // own memory, which only a board that shows frames from there takes in
    // front (moy_play.h); with the VM down no frame hand-off is taken, and
    // the kernel's present shows the canvas the cart's blits write.
    bool wasm = moycore_RUN.wasm;
    int vsy, vh;
    if (F.ops == NULL || r->rt->vm || r->in == NULL
            || !front_view(r, moycore_RUN.c.canvas.h, &vsy, &vh) || r->info.raised
            || (!r->info.vm_down && (wasm ? F.ops->frame == NULL || moycore_wasm_owed == NULL
                                          : strcmp(r->rt->name, "lua") != 0))) {
        return MOY_PLAY_NORT;
    }
    int w = 0, h = 0;
    if (F.ops->canvas(F.ops->ctx, &w, &h) == NULL || w != moycore_RUN.c.canvas.w
            || h != moycore_RUN.c.canvas.h) {
        return MOY_PLAY_NORT;           // a canvas the present does not compose
    }
    F.run = run;
    F.live = true;
    F.back = false;
    return MOY_PLAY_OK;
}

// A compiled run's frame as the console takes it back: nothing the board
// started still reads the cart's memory or its copy, and the canvas holds
// the frame (the console's composite shows the canvas).
static void front_settle(void) {
    run_t *r = live(F.run);
    if (r != NULL && r->prog != 0u) {
        if (F.ops->frame_fence != NULL) {
            F.ops->frame_fence(F.ops->ctx);
        }
        if (F.ops->frame_show != NULL) {
            F.ops->frame_show(F.ops->ctx);
        }
        moy_screen_slot_lend(r->prog, 0);
        prog_settle(r);
        return;
    }
    if (!moycore_RUN.wasm || F.ops->frame == NULL || moycore_wasm_settle == NULL) {
        return;
    }
    if (F.ops->frame_fence != NULL) {
        F.ops->frame_fence(F.ops->ctx);
    }
    if (F.ops->frame_show != NULL) {
        F.ops->frame_show(F.ops->ctx);
    }
    moycore_wasm_settle();
}

static int front_ended(int why) {
    run_t *r = live(F.run);
    if (r != NULL) {
        if (r->prog == 0u) {
            moycore_run_use(r->mc);
        }
        front_settle();
    }
    moy_play_end(F.run, why);
    F.back = false;
    F.live = false;
    return -1;
}

bool moy_play_front_end(int why) {
    if (!moy_play_front_live()) {
        return false;
    }
    front_ended(why);
    return true;
}

static int front_back(void) {
    front_settle();
    F.back = false;
    F.live = false;                     // the console drives the run from here
    return -1;
}

static int front_prog(run_t *r, uint32_t now, uint32_t dt_us, uint32_t held,
                      uint32_t pressed);

int moy_play_front_frame(uint32_t now, uint32_t dt_us) {
    run_t *r = live(F.run);
    if (!F.live || r == NULL) {
        F.live = false;
        return -1;
    }
    if (r->prog == 0u) {
        moycore_run_use(r->mc);         // the canvas below is its row's
    }
    if (F.back) {
        return front_back();
    }
    // A Ctrl-C ends the run; the console's next upcall raises it.
    if (moy_play_interrupt_pending != NULL && moy_play_interrupt_pending()) {
        return front_ended(MOY_PLAY_END_SERIAL);
    }
    // The link asks the console for a cart: the console's frame opens it.
    moy_match_t *m = moy_match_kernel();
    if (m != NULL && m->act != MOY_MATCH_ACT_NONE) {
        return front_back();
    }
    uint32_t held = 0, pressed = 0;
    moy_input_masks(r->in, MOY_INPUT_UNION, &held, &pressed);
    // The console's keys -- Super (`start`) and Esc, whose pause menu holds the
    // run (a text game's is typed, and pauses it held), F11, a chord of Ctrl, Alt
    // or Super -- and an input of another kind taken up, whose Start is another
    // button (Player.follow_buttons): the console's frame -- this same loop frame
    // -- takes the press. With the VM stopped there is none: Super and Esc end
    // the run, and nothing else does.
    if (pressed & (r->info.vm_down ? MOY_PLAY_PAUSE_BUTTONS : MOY_PLAY_CONSOLE_BUTTONS)) {
        return front_back();
    }
    int32_t key = moy_input_key_event(r->in);
    if (!r->info.vm_down
        && ((MOY_INPUT_MODS(key) & ~MOY_INPUT_MOD_SHIFT) || (key & 0xFFFF) == 0x1B
            || moy_input_changed(r->in))) {
        return front_back();
    }
    // The fingers: the pointer and the other contacts, in glass pixels. The
    // console's touch pad beside the game (moy_tpad.h, armed by the console
    // where it stands still beside this run) takes its own first: a press on
    // its stick, A, B or a pill is the pad's to its release, one on pause or
    // on Start's pill the console's. Every other press outside the game, in the glass around it,
    // is the console's too: its frame -- this same loop frame -- takes it.
    moy_input_sample_t smp;
    moy_input_sample(r->in, &smp);
    moy_input_contact_t c[MOY_INPUT_CONTACTS];
    uint8_t nc = F.ops->map != NULL ? moy_input_sample_contacts(r->in, c, MOY_INPUT_CONTACTS) : 0;
    // its answer by sign (moy_tpad.h): BACK negative, MINE positive
    int pad = 0;
    if (F.ops->map != NULL && moy_tpad_front != NULL) {
        pad = moy_tpad_front(r->in, &smp, c, nc);
        if (pad < 0) {
            return front_back();
        }
    }
    // The pointer, in the run's canvas: none while the pad holds it.
    if (smp.any && F.ops->map != NULL) {
        int32_t x = smp.x, y = smp.y;
        bool in = F.ops->map(F.ops->ctx, &x, &y) && pad <= 0;
        // a press outside the game, or on the notification banner over it,
        // which the console's next frame opens
        if (smp.edge && pad <= 0 && in && moy_chrome_note_at(x, y, now)) {
            moy_chrome_note_press();
            return front_back();
        }
        if (smp.edge && !in && pad <= 0) {
            return front_back();
        }
        moy_input_cart_pointer(r->ptr, x, y, (in && smp.down ? 3 : 0) | (in && smp.edge ? 4 : 0));
    }
    // The other contacts, into the run's touch(1)..touch(4), each mapped as
    // the pointer is; one the pad holds is not the game's (C_OUT).
    for (uint8_t i = 0; i < nc; i++) {
        if (c[i].flags & MOY_INPUT_C_PRIMARY) {
            continue;
        }
        int32_t x = c[i].x, y = c[i].y;
        if (!F.ops->map(F.ops->ctx, &x, &y) || (c[i].flags & MOY_INPUT_C_OUT)) {
            if (c[i].flags & MOY_INPUT_C_EDGE) {
                return front_back();
            }
            c[i].flags |= MOY_INPUT_C_OUT;
        }
        c[i].x = x;
        c[i].y = y;
    }
    if (r->prog != 0u) {
        return front_prog(r, now, dt_us, held, pressed);
    }
    if (r->mc != NULL) {
        moy_input_slots_frame(r->slots, c, nc, r->mc->c.canvas.w, r->mc->c.canvas.h);
    }
    // The ticks: the match's clock, the tick model's plan, or the loop's.
    float dt = (float)dt_us / 1000000.0f;
    uint8_t ticks = 1;
    bool render = true;
    if (moy_play_lockstep(F.run, now, &ticks)) {
        moy_match_t *mm = moy_match_kernel();
        dt = 1.0f / (float)moy_lockstep_hz_at(mm, mm->s.frame - 1);
        // A matched game draws the frames it simulates and no others: a draw
        // between ticks, or over a stalled one, is a present the stall's
        // retry waits behind (the console's path draws on the due tick).
        render = ticks > 0;
    } else if ((r->flags & MOY_PLAY_PACED) && r->tick != NULL && r->tick->rate > 0) {
        render = moy_tick_plan(r->tick, (moy_tick_real_t)dt, &ticks);
        if (ticks == 0) {
            moy_input_keep_edges(r->in);
        }
        dt = 1.0f / (float)r->tick->rate;
    } else {
        ticks = 1;                      // unpaced: one tick a loop frame
        if (dt > MOY_PLAY_FREE_DT) {
            dt = MOY_PLAY_FREE_DT;      // a stall slows time, never jumps it
        }
    }
    int w = 0, h = 0;
    uint16_t *px = F.ops->canvas(F.ops->ctx, &w, &h);
    if (px == NULL || w != moycore_RUN.c.canvas.w || h != moycore_RUN.c.canvas.h) {
        return front_back();
    }
    moycore_RUN.c.canvas.pix = (moy_pixel *)px;
    // A compiled run's frame: what the board started on the last one reads
    // the cart's memory no more once its next hook runs.
    bool shows = moycore_RUN.wasm && F.ops->frame != NULL && moycore_wasm_owed != NULL;
    if (shows && F.ops->frame_fence != NULL) {
        F.ops->frame_fence(F.ops->ctx);
    }
    if (shows && F.ops->frame_show != NULL) {
        F.ops->frame_show(F.ops->ctx);
    }
    uint32_t out = 0;
    int rc = moy_play_frame(F.run, ticks, dt, render, &out);
    if (rc == MOY_PLAY_RAISED) {
        return front_back();            // the console's next frame reports it
    }
    if (rc != MOY_PLAY_OK) {
        return front_back();
    }
    if (out & MOY_PLAY_QUIT) {
        return front_ended(MOY_PLAY_END_QUIT);
    }
    // a view the console composes; else the rows of it the glass shows
    int vsy, vh;
    if (!front_view(r, h, &vsy, &vh)) {
        return front_back();
    }
    if (render && shows) {
        // The frame the cart blitted goes from its memory; a banner over it,
        // or a layout the board does not show, is written into the canvas
        // first. A frame the cart did not replace is on the glass already.
        const uint16_t *lut = NULL;
        bool kept = false;
        const uint8_t *fr = moycore_wasm_owed(&lut, &kept);
        if (moy_chrome_overlay_up(now)) {
            moycore_wasm_settle();
        } else if (fr != NULL) {
            const uint8_t *copy = NULL;
            if (F.ops->frame(F.ops->ctx, fr, lut, &copy)) {
                moycore_wasm_presented(copy);
                return 1;
            }
            moycore_wasm_settle();
        } else if (kept) {
            F.ops->present(F.ops->ctx, false);
            return 0;
        }
    }
    if (render && moy_chrome_overlay_up(now)) {
        px = (uint16_t *)moycore_RUN.c.canvas.pix;  // a cover moved it
        if (F.ops->over != NULL) {
            px = F.ops->over(F.ops->ctx, moycore_RUN.c.con.has_bg || moycore_RUN.backdrop);
        }
        moy_chrome_overlay_draw(px + (size_t)vsy * (size_t)w, w, vh,
                                moycore_RUN.c.canvas.wire, now);
    }
    F.ops->present(F.ops->ctx, render);
    return render ? 1 : 0;
}

// One loop frame of a native game in front: its frame message (the buttons,
// the pointer, the key typed, the milliseconds since the last message), its
// next frame waited for as the console's frame waits (elf_run.py's
// ElfGame), its audio verbs into the session, and the frame it presented
// shown from its screen through the board's `frame` op -- a palette frame's
// colours put in the wire order first -- or written into the canvas.
static int front_prog(run_t *r, uint32_t now, uint32_t dt_us, uint32_t held,
                      uint32_t pressed) {
    if (moy_match_kernel() != NULL && moy_match_kernel()->s.live) {
        return front_back();
    }
    float dt = (float)dt_us / 1000000.0f;
    uint8_t ticks = 1;
    if ((r->flags & MOY_PLAY_PACED) && r->tick != NULL && r->tick->rate > 0) {
        moy_tick_plan(r->tick, (moy_tick_real_t)dt, &ticks);
        if (ticks == 0) {
            moy_input_keep_edges(r->in);
        }
    }
    int32_t *in = r->prog_in;
    if (r->muted) {
        held = pressed = 0;
    }
    r->prog_pressed |= moy_play_cart_mask(pressed, r->info.buttons);
    if (in != NULL && r->prog_n > IN_KEY) {
        in[IN_X] = r->muted ? 0 : r->ptr[0];
        in[IN_Y] = r->muted ? 0 : r->ptr[1];
        in[IN_PTR] = r->muted ? 0 : r->ptr[2];
        int32_t key = r->muted ? 0 : moy_input_last_key(r->in);
        if (key != 0 && r->prog_key == 0) {
            r->prog_key = key;
        }
        in[IN_KEY] = r->prog_key;
    }
    int rc = 0;
    if (ticks > 0) {
        uint32_t ms = (uint32_t)((uint64_t)dt_us * ticks / 1000u);
        uint32_t wait = dt_us * ticks;
        r->prog_ms += ms;
        // The board's last show reads the screen no more: the call may let
        // it go to the game's next present.
        if (F.ops->frame_fence != NULL) {
            F.ops->frame_fence(F.ops->ctx);
        }
        wait = wait > PROG_WAIT_US ? PROG_WAIT_US : wait;
        if (F.ops->frame_show != NULL && moy_os_game_await != NULL) {
            // The message first, so the game works on its frame while the
            // last one's show comes to its end; then the wait for its
            // present.
            rc = moy_os_game_frame(r->prog, moy_play_cart_mask(held, r->info.buttons),
                                   r->prog_pressed, r->prog_ms, 0u, in, r->prog_n);
            F.ops->frame_show(F.ops->ctx);
            if (rc >= 0 && !(rc & MOY_SCREEN_SLOT_SHOWN)) {
                int got = moy_os_game_await(r->prog, wait);
                rc = got < 0 ? got : (rc | got);
            }
        } else {
            rc = moy_os_game_frame(r->prog, moy_play_cart_mask(held, r->info.buttons),
                                   r->prog_pressed, r->prog_ms, wait, in, r->prog_n);
        }
        if (rc < 0) {
            // It ended: the console's next frame says how, from its own
            // frame call, and the front takes it no more.
            r->prog_over = true;
            return front_back();
        }
        if (rc & MOY_SCREEN_SLOT_SENT) {
            r->prog_pressed = r->prog_ms = 0;
            r->prog_key = 0;
            r->ptr[2] &= ~4;
            if (in != NULL && r->prog_n > IN_KEY) {
                in[IN_PTR] &= ~4;       // the console's frames fill the same words
            }
            if (r->prog_n > IN_KEYREP) {
                in[IN_REP] = in[IN_KEYREP] = 0;
            }
        }
        r->info.ticks += ticks;
    }
    if (moy_os_game_sound != NULL && r->audio != 0u) {
        int32_t q[AQ_SLOTS * PROG_SOUNDS];      // moy_os.h's rows are AQ rows
        int n = moy_os_game_sound(r->prog, q, PROG_SOUNDS);
        for (int i = 0; i < n && aud_op(r, q + AQ_SLOTS * i); i++) {
        }
    }
    r->info.frames++;
    // Its pmem, saved while it plays as a compiled run's is (moycore_run.h's
    // MOYCORE_PMEM_SAVE_MS): the image the game handed over, where it moved.
    if (r->prog_pmem_ms == 0u) {
        r->prog_pmem_ms = now;
    }
    if (r->prog_pmem[0] && moy_os_game_pmem != NULL && moy_save_pmem != NULL
            && now - r->prog_pmem_ms >= MOYCORE_PMEM_SAVE_MS) {
        int32_t cells[256];
        r->prog_pmem_ms = now;
        if (moy_os_game_pmem(r->prog, cells) == 1
                && moy_save_pmem(r->prog_pmem, cells) == SAVE_NOT_HERE) {
            r->prog_pmem[0] = 0;        // the console saves it at the run's end
        }
    }
    int w = 0, h = 0;
    uint16_t *px = F.ops->canvas(F.ops->ctx, &w, &h);
    if (px == NULL) {
        return front_back();
    }
    bool over = moy_chrome_overlay_up(now);
    if (!(rc & MOY_SCREEN_SLOT_SHOWN) && !over) {
        F.ops->present(F.ops->ctx, false);  // the last frame is on the glass
        return 0;
    }
    // A SIZED frame (moy_screen_slot.h) is the board's to scale where it has
    // the op for it. Anywhere else the slot scales it into its own pixels,
    // which lets the game go, and those are the frame from here on.
    int geo[6];
    const uint8_t *big = (rc & MOY_SCREEN_SLOT_SHOWN) ? moy_screen_slot_sized_frame(r->prog, geo)
                         : NULL;
    if (big != NULL && !over && F.ops->frame_sized != NULL) {
        const uint8_t *copy = NULL;
        if (F.ops->frame_sized(F.ops->ctx, big, geo, &copy)) {
            if (copy != NULL && F.ops->frame_fence != NULL) {
                F.ops->frame_fence(F.ops->ctx);
            } else {
                copy = NULL;
            }
            moy_screen_slot_shown(r->prog, copy);
            return 1;
        }
    }
    if (big != NULL) {
        moy_screen_slot_shown(r->prog, NULL);
    }
    if ((rc & MOY_SCREEN_SLOT_SHOWN) && !over && F.ops->frame != NULL) {
        int sw = 0, sh = 0;
        const uint8_t *fr = prog_screen(r, &sw, &sh);
        uint16_t lut[256];
        const uint16_t *lp = NULL;
        if (!(rc & MOY_SCREEN_SLOT_DIRECT)) {
            moy_screen_slot_lut(r->prog, lut, r->prog_wire, r->prog_in[IN_SWAP] != 0);
            lp = lut;
        }
        if (fr != NULL && moy_screen_slot_held(r->prog) && F.ops->frame_held(F.ops->ctx, fr, lp)) {
            moy_screen_slot_shown(r->prog, fr);     // the console's until the next one is
            return 1;
        }
        const uint8_t *copy = NULL;
        if (fr != NULL && F.ops->frame(F.ops->ctx, fr, lp, &copy)) {
            // A lent frame goes back to its game once the show has its copy
            // (moy_screen_slot.h's THE LEND): the game draws its next frame
            // while the panel takes this one.
            if (copy != NULL && F.ops->frame_fence != NULL) {
                F.ops->frame_fence(F.ops->ctx);
            } else {
                copy = NULL;
            }
            moy_screen_slot_shown(r->prog, copy);
            return 1;
        }
    }
    if (rc & MOY_SCREEN_SLOT_SHOWN) {
        moy_screen_slot_shown(r->prog, NULL);   // the frame is the slot's own now
    }
    prog_settle(r);
    if (F.ops->cover != NULL) {
        px = F.ops->cover(F.ops->ctx);
    }
    if (over) {
        moy_chrome_overlay_draw(px, w, h, r->prog_wire, now);
    }
    F.ops->present(F.ops->ctx, true);
    return 1;
}

// -- the serial words' Player half -------------------------------------------------

static int jstr(char *o, size_t n, const char *v) {
    char q[128];
    size_t k = moy_json_quote(v, strlen(v), q, sizeof(q));
    if (k == 0 || k >= sizeof(q)) {
        return snprintf(o, n, "null");
    }
    q[k] = 0;
    return snprintf(o, n, "%s", q);
}

#define PUT(...) do { int _k = snprintf(o + at, at < n ? n - at : 0, __VA_ARGS__); \
                      if (_k > 0) at += (size_t)_k; } while (0)
#define PUTS(v) do { int _k = jstr(o + at, at < n ? n - at : 0, (v)); \
                     if (_k > 0) at += (size_t)_k; } while (0)

static void ups(char *o, size_t n, size_t *pat, const uint32_t *u) {
    size_t at = *pat;
    for (int k = 0; k < MOY_UPC_CLASSES; k++) {
        PUT("%s%u", k ? ", " : "[", (unsigned)u[k]);
    }
    PUT("]");
    *pat = at;
}

size_t moy_play_state_json(char *o, size_t n) {
    size_t at = 0;
    if (!moy_play_front_live()) {
        PUT("null");
        return at;
    }
    run_t *fr = live(F.run);
    const moy_play_info_t *i = &fr->info;
    uint32_t frame[MOY_UPC_CLASSES], total[MOY_UPC_CLASSES], since[MOY_UPC_CLASSES];
    moy_loop_upcalls(frame, total);
    for (int k = 0; k < MOY_UPC_CLASSES; k++) {
        since[k] = total[k] - fr->upc0[k];
    }
    PUT("{\"screen\": \"desktop\", \"front\": true, \"vm\": %s, \"cart\": ",
        moy_loop_vm == NULL || moy_loop_vm() ? "true" : "false");
    PUTS(i->title);
    PUT(", \"cart_error\": null, \"notice\": null, \"frames\": %u, \"run\": "
        "{\"runtime\": ", (unsigned)i->frames);
    PUTS(i->runtime);
    PUT(", \"vm_free\": %s, \"why\": \"%s\", \"stop\": \"%s\", \"vm_down\": %s}, "
        "\"play\": {\"runtime\": ",
        i->vm_free ? "true" : "false", moy_play_why_name(i->why),
        moy_play_stop_name(i->stop_why), i->vm_down ? "true" : "false");
    PUTS(i->runtime);
    PUT(", \"frames\": %u, \"ticks\": %u, \"upcalls\": ", (unsigned)i->frames,
        (unsigned)i->ticks);
    ups(o, n, &at, since);
    if (i->stack_open == MOY_PLAY_NO_STACK) {
        PUT(", \"stack\": [null, null, null]}");
    } else {
        PUT(", \"stack\": [null, %u, %u]}", (unsigned)i->stack_open,
            (unsigned)i->stack_frame);
    }
    PUT(", \"upcalls\": ");
    ups(o, n, &at, frame);
    PUT(", \"upcall_totals\": ");
    ups(o, n, &at, total);
    if ((fr->flags & MOY_PLAY_PACED) && fr->tick != NULL && fr->tick->rate > 0) {
        PUT(", \"tick\": [%d, %u, %u, %s]", fr->tick->rate, (unsigned)fr->tick->div,
            (unsigned)fr->tick->misses, fr->tick->steady ? "true" : "false");
    } else {
        PUT(", \"tick\": null");
    }
    moy_match_t *m = moy_match_kernel();
    if (m == NULL) {
        PUT(", \"link\": null}");
    } else if (m->s.live) {
        // `lockstep`: the frame, the distinct ticks that stalled (the stall
        // rate #65 holds is this over the frame), every stalled advance, the delay.
        PUT(", \"link\": [%s, %d, true, %ld], \"lockstep\": [%ld, %u, %u, %d]}",
            m->active ? "true" : "false", moy_match_peer_count(m, 0), (long)m->s.frame,
            (long)m->s.frame, (unsigned)m->s.stall_ticks, (unsigned)m->s.stalls,
            m->s.delay);
    } else {
        PUT(", \"link\": [%s, %d, false, null]}", m->active ? "true" : "false",
            moy_match_peer_count(m, 0));
    }
    return at;
}

// -- the running set (moy_play.h, THE RUNNING SET) -------------------------------

#include "moy_lease.h"
#include "moy_vmq.h"
#include "moy_super.h"
#pragma weak moy_log_spawn
#pragma weak moy_log_write
#pragma weak moy_log_set_current
#pragma weak moy_lease_sweep
#include "moy_dev.h"
#pragma weak moy_dev_sweep
#pragma weak moy_vmq_drop
#pragma weak moy_super_forget

// The rows oldest first, `n` of them; `serving` a row's pid or 0. Static and
// small: the set costs what its rows are, in a board's .bss.
static struct {
    uint32_t pid[MOY_PLAY_SET];
    uint8_t at[MOY_PLAY_SET];
    uint8_t n;
    uint32_t serving;
} g_set;

static int set_of(uint32_t pid) {
    for (uint8_t i = 0; pid != 0u && i < g_set.n; i++) {
        if (g_set.pid[i] == pid) {
            return i;
        }
    }
    return -1;
}

uint32_t moy_play_front_pid(void) {
    for (uint8_t i = 0; i < g_set.n; i++) {
        if (g_set.at[i] == MOY_PLAY_AT_FRONT) {
            return g_set.pid[i];
        }
    }
    return 0u;
}

// The current process, derived: the served run's, the front's, the shell's.
static void set_current(void) {
    if (moy_log_set_current == NULL) {
        return;
    }
    uint32_t pid = g_set.serving != 0u ? g_set.serving : moy_play_front_pid();
    moy_log_set_current(pid != 0u ? pid : MOY_LOG_SHELL);
}

static void set_place(uint8_t at_front_goes) {
    for (uint8_t i = 0; i < g_set.n; i++) {
        if (g_set.at[i] == MOY_PLAY_AT_FRONT) {
            g_set.at[i] = at_front_goes;
        }
    }
}

int moy_play_begin(const char *name, uint8_t at, uint32_t *pid) {
    *pid = moy_log_spawn != NULL ? moy_log_spawn(name != NULL ? name : "cart") : 0u;
    if (*pid == 0u) {
        return MOY_PLAY_NOMEM;
    }
    if (moy_log_write != NULL && name != NULL) {
        char line[64];
        int k = snprintf(line, sizeof(line), "start %s", name);
        moy_log_write(MOY_LOG_INFO, *pid, line,
                      k < 0 ? 0u : (size_t)k < sizeof(line) ? (size_t)k : sizeof(line) - 1u);
    }
    if (g_set.n >= MOY_PLAY_SET) {
        return MOY_PLAY_FULL;
    }
    if (at == MOY_PLAY_AT_FRONT) {
        set_place(MOY_PLAY_AT_BACK);
    }
    g_set.pid[g_set.n] = *pid;
    g_set.at[g_set.n] = at <= MOY_PLAY_AT_OWN ? at : MOY_PLAY_AT_BACK;
    g_set.n++;
    set_current();
    moy_play_ticking(*pid);             // its load runs next
    return MOY_PLAY_OK;
}

int moy_play_detach(uint32_t pid) {
    int i = set_of(pid);
    if (i >= 0 && g_set.at[i] == MOY_PLAY_AT_FRONT) {
        g_set.at[i] = MOY_PLAY_AT_BACK;
    }
    set_current();
    return i >= 0 ? MOY_PLAY_OK : MOY_PLAY_STALE;
}

int moy_play_promote(uint32_t pid) {
    int i = set_of(pid);
    set_place(MOY_PLAY_AT_BACK);
    if (i >= 0) {
        g_set.at[i] = MOY_PLAY_AT_FRONT;
    }
    set_current();
    return i >= 0 || pid == 0u ? MOY_PLAY_OK : MOY_PLAY_STALE;
}

// The C half of process `pid`'s end: what the kernel holds for it.
static void sweep(uint32_t pid) {
    if (pid == s_named) {
        arm("");                        // the board survived it
        s_named = 0u;
    }
    if (moy_dev_sweep != NULL) {
        moy_dev_sweep(pid);             // ahead of its leases: a WebSocket's goodbye needs the radio
    }
    if (moy_lease_sweep != NULL) {
        moy_lease_sweep(pid);
    }
    if (moy_evq_close != NULL) {
        moy_evq_close(pid);
    }
    if (moy_vmq_drop != NULL) {
        moy_vmq_drop(pid);
    }
    if (moy_super_forget != NULL) {
        moy_super_forget(pid);
    }
}

int moy_play_close(uint32_t pid, const char *why) {
    if (pid <= MOY_LOG_SHELL) {
        return MOY_PLAY_STALE;          // the kernel and the shell never end
    }
    int i = set_of(pid);
    if (i >= 0) {
        if (moy_log_write != NULL) {
            const char *w = why != NULL ? why : "exit";
            moy_log_write(MOY_LOG_INFO, pid, w, strlen(w));
        }
        for (uint8_t k = (uint8_t)i; k + 1u < g_set.n; k++) {
            g_set.pid[k] = g_set.pid[k + 1u];
            g_set.at[k] = g_set.at[k + 1u];
        }
        g_set.n--;
        if (g_set.serving == pid) {
            g_set.serving = 0u;
        }
    }
    sweep(pid);
    if (i >= 0) {
        set_current();
    }
    if (g_set.n == 0u && W.since == 0u) {
        watch_run(g_runs != NULL && any_live());
    }
    return i >= 0 ? MOY_PLAY_OK : MOY_PLAY_STALE;
}

uint32_t moy_play_serve(uint32_t pid) {
    uint32_t was = g_set.serving;
    g_set.serving = set_of(pid) >= 0 ? pid : 0u;
    set_current();
    return was;
}

bool moy_play_set_at(uint32_t i, uint32_t *pid, uint8_t *place) {
    if (i >= g_set.n) {
        return false;
    }
    *pid = g_set.pid[i];
    *place = g_set.at[i];
    return true;
}

void moy_play_set_reset(void) {
    while (g_set.n > 0u) {
        moy_play_close(g_set.pid[g_set.n - 1u], "stop");
    }
    g_set.serving = 0u;
    set_current();
}
