// moycore's compiled cart: a wasm cart's run on this console, its files, the
// engine's callbacks, and the module's verbs for it (`wasm_open`,
// `files_keep`, `frame`, ...).

#include "moy_kmem.h"

#include "modmoycore_int.h"
#include "moy_proc.h"
#include "moycore_files.h"
#if MOYCORE_WASM
#include "moy_play.h"
// The board's serial line out (native/moy_kernel), weak: a host has none.
void moy_kernel_say(const char *line);
#pragma weak moy_kernel_say
#include "moycore_imports.h"
#endif

// -- the compiled cart (docs/history/wasm_tier_plan_2026-09.md, phase 3) -----------
//
// A "runtime": "wasm" cart runs on THIS console -- the same canvas, snapshot,
// audio queue, pmem and flags a Lua cart has -- with libmoy's wasm binding
// (libmoy/moy_wasm.c, vendored) as its import table in place of a Lua state.
// The ENGINE is native/moy_wasm: the runtime, the load, the provenance key and
// the thread everything WAMR does runs on (moy_wasm_session.h). This half binds
// and nothing else: it registers the table, checks the module's shape against
// the manifest, binds the instance to the console, and calls the three hooks --
// each on the engine's thread, through the callbacks below.
//
// Every host callback the binding reaches from that thread is C, and none
// calls Python: a read or write against the console, the config table C
// holds, and the cart's files -- `read` and the written files, moy_files' C
// over the kernel's volume -- which run on the VM's task through
// moy_wasm_on_vm while it waits on the call.
// `snd` goes to the speaker's mixer where the board has one: each run opens a
// stream of its own (moy_audio_snd.h, MOY_AUDIO_SND), which the feeder mixes
// beside every other open run's; where it has none the binding drains it by
// the clock.
//
// Compiled only when an engine is in the build: the boards' (native/moy_wasm,
// WAMR -- its cmake defines MOY_WASM) or the browser's (native/moy_wasm_web,
// the page's own WebAssembly engine -- its Makefile fragment defines
// MOY_WASM_JS). Both implement the same session surface; where libmoy's
// binding differs by engine (moy_wasm.h) -- registering the table, checking a
// loaded module, binding, calling a hook, par's lanes, the frame hand-off --
// so do the callbacks below, and nothing else does. The MicroPython surface
// below is unconditional so qstr scanning, which does not see those defines,
// finds every name.

enum { WCALL_INIT = 0, WCALL_UPDATE, WCALL_DRAW, WCALL_LAYOUT };

#if MOYCORE_WASM

#define MX_ON_VM(fn, arg) moy_wasm_on_vm(fn, arg)
#include "moycore_wasm_ext.h"

// A compiled cart's run state, its run's row's (`wr`): several compiled runs
// are several rows, each with its engine session, and every call here reads
// the CURRENT row's. Allocated per run, from PSRAM where there is any:
// libmoy's per-run struct alone is about 4 KB (eight layer canvases), and as
// static data it would sit in internal SRAM for the whole boot -- the
// resource the S3 boards gate the tier on.
typedef struct moycore_wrun {
    moy_wasm w;                  // libmoy's per-run state for the table
    void *sess;                  // its engine session (moy_wasm_session_current)
    int take;                    // take_frames' TAKE_* for this run
    int tl;                      // the board's timed lanes are this run's
    int snd;                     // its own speaker stream (moy_audio_snd.h), 0: none
    int dead;                    // trapped: never called again
    char dir[192];               // the cart's folder: `read`'s only root
    char keep_dir[320];          // where its written files are kept
    moy_files_t *files;          // its files' session (moy_files.h)
    char *writable;              // the manifest's "writable", libmoy's form
    int32_t layout[3];           // the (w, h, fs) WCALL_LAYOUT passes `_layout`
    int has_layout;              // the last WCALL_LAYOUT found the export
    uint32_t exts;               // the Moybyte extensions it declares (moycore_wasm_ext.h)
#if MOYCORE_APP
    moy_app_run_t app;           // the app's run its imports from the extension serve
#endif
#if MOY_WASM
    // The import table's registration storage: WAMR sorts it in place and
    // points at it until the runtime is destroyed, so it lives as long as
    // this struct does -- freed by moycore_wasm_end, after the session's teardown.
    NativeSymbol *natives;
    // The app extension's rows, registered where they are: const, generated
    // in WAMR's lookup order (moy_wasm_register_rows).
    const NativeSymbol *app_natives;
    // Moybyte's extension tables (moycore_wasm_ext.h), registered as they are.
    int exts_registered;
#endif
} wrun_t;

#define WR (moycore_RUN.wr)

// The app ABI's import adapter (native/moy_app/moy_app_wasm.h): the rows a
// compiled app imports from module "moybyte.app", WAMR's NativeSymbol field
// for field, and the load's grant check. Weak: an image without native/moy_app
// (the Zero) has no extension, and a module importing from it is refused as
// any import outside "moy" is.
#define APP_EXT "moybyte.app"
#if __has_include("moy_app_wasm.h")
#include "moy_app_wasm.h"
#else
const moy_app_native_t *moy_app_wasm_natives(uint32_t *count);
int moy_app_wasm_admit(const moy_app_run_t *r, const uint8_t *head, size_t n, char *err, size_t errlen);
#endif
#pragma weak moy_app_wasm_natives
#pragma weak moy_app_wasm_admit

// The run a native's call is for (moy_app_wasm.h): the engine's handle on the
// call -- the instance's exec env, its custom data libmoy's binding, or in
// the browser the binding itself -- to the process row that binding is the
// engine of (moy_proc.h), or, for a run no Player launched, to the session's.
#if MOYCORE_APP
const struct moy_app_run *moy_app_wasm_run_of(void *e)
{
    if (!e) return NULL;
#if MOY_WASM
    wasm_module_inst_t inst = wasm_runtime_get_module_inst((wasm_exec_env_t)e);
    e = inst ? wasm_runtime_get_custom_data(inst) : NULL;
    if (!e) return NULL;
#endif
    if (((const moy_wasm *)e)->items) return NULL;   // a par item calls no import
    if (moy_proc_of_engine(e)) return moy_proc_app_of(e);
    return WR && e == (void *)&WR->w && WR->app.g ? &WR->app : NULL;
}
#endif

// The extension's table for libmoy's check: only for a run that holds an app
// grant (the Player makes one for a compiled user app or game that declares
// the extension), so a cart that declares none imports none of its rows.
static uint32_t app_ext(moy_wasm_ext *x)
{
    uint32_t n = 0;
#if MOYCORE_APP
    if (moy_app_wasm_natives == NULL || !WR || WR->app.g == 0) return 0;
#else
    return 0;
#endif
    x->module = APP_EXT;
    x->rows = (const NativeSymbol *)moy_app_wasm_natives(&n);   // its layout
    x->count = n;
    return 1;
}

const uint8_t *moycore_whead;   // the canonical .wasm's head, for the check
size_t moycore_whead_len;
uint32_t moycore_wpages;        // the manifest's "memory"

static void *wmem_calloc(size_t n, size_t size)
{
    return moy_kalloc(n * size, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

static void wmem_free(void *p)
{
    moy_kfree(p);
}

static void files_close(void);

// The UI engine's store of a compiled app's pages (native/moy_uitree/moy_uitree_wasm.h),
// where the image has the engine.
void moy_uitree_wasm_end(void);
#pragma weak moy_uitree_wasm_end

static void wrun_free(wrun_t *r)
{
    // Its process row names its engine no longer: a process that outlives
    // its run (ended, not yet reaped) must not answer for the next run
    // allocated where this one was (moy_proc_of_engine).
    uint32_t ph = moy_proc_of_engine(&r->w);
    if (ph) moy_proc_bind(ph, NULL, NULL);
    if (r == WR) files_close();
#if MOY_AUDIO_SND
    // its stream out of the mix: a run state freed by the next begin (the
    // retry on the interpreter after the module was refused) included
    if (r->snd) moy_audio_snd_close(r->snd);
#endif
    if (moy_uitree_wasm_end != NULL) moy_uitree_wasm_end();
#if MOY_WASM
    wmem_free(r->natives);
#endif
    wmem_free(r->writable);
    wmem_free(r);
}

#if MOY_WASM
// The board has one set of timed lanes, the newest compiled run's: the run
// starting them takes them from every other row's.
static void lanes_take(void)
{
    for (int i = 0; i < MOYCORE_RUNS; i++) {
        moycore_run *r = moycore_run_at(i);
        if (r == NULL || r == moycore_run_row || r->wr == NULL) continue;
        r->wr->tl = 0;
    }
}
#endif

// -- the cart's files: its own folder and its written ones (SPEC.md 16.12) --
//
// Every request is moy_files' C over the kernel's volume
// (native/moy_store/moy_files.h), run on the VM's task through moy_wasm_on_vm
// while it waits on the call, and no Python is called: the volume's borrow
// resolves through the VM's mount table, and an internal-flash write disables
// the cache, which the session's PSRAM stack must not be running on. Each op
// runs inside the board's bus gate (moy_vol_gate_enter): on the T-Deck the
// card shares the panel's SPI host, and the gate drains the flush and holds
// the next one off for the op's length, as the Python store's session does.
// libmoy's binding holds every path to the manifest's "writable" entries and
// the size cap before it reaches these.
//
// THE KEEPER. In the browser the VFS is memory and OPFS the store of record:
// once the page's keeper is on (files_keep), a write is refused when the
// browser's last word on its room says it will not fit, and every write and
// erase is logged for the keeper to make durable (files_kept, drained by
// firmware/web_runner/carts_link.py's pump), in the order they were made.

enum { FOP_READ, FOP_WRITTEN, FOP_WRITE, FOP_ERASE, FOP_LIST };

typedef struct {
    int op;
    const char *path;            // the path, read's name, or list's prefix
    const uint8_t *data;         // write's
    uint32_t offset;             // the reads'
    uint32_t index;              // list's
    uint8_t *dst;                // the reads' and list's
    uint32_t len;                // write's length; the reads' and list's room
    int32_t r;
} wfiles_t;

static struct {
    int on;                      // the page's keeper is listening
    int known;                   // the browser has said how much room it has
    uint64_t usage, quota;
    char *log;                   // "<op><cart id>\0<key>\0" per entry
    size_t n, cap;
} g_keep;

// A write ('p') or an erase ('d') of `path` logged for the keeper, for the
// cart whose files are kept in `keep_dir` (a Lua run's too, moycore_files.h).
void moycore_keep_log(char op, const char *keep_dir, const char *path)
{
    char key[3 * MOY_FILES_PATH + 1];
    const char *id;
    size_t pn = strlen(path), kn, idn, need;
    char *log;
    if (!g_keep.on || !keep_dir[0]) return;
    kn = moy_files_key((const uint8_t *)path, pn, key, sizeof(key));
    if (kn == 0) return;
    id = strrchr(keep_dir, '/');
    id = id ? id + 1 : keep_dir;
    idn = strlen(id);
    need = g_keep.n + 1 + idn + 1 + kn + 1;
    if (need > g_keep.cap) {
        size_t cap = g_keep.cap ? g_keep.cap : 256;
        while (cap < need) cap *= 2;
        if ((log = (char *)moy_krealloc(g_keep.log, cap, MOY_LIFE_KEPT, MOY_KMEM_LIBC)) == NULL) return;
        g_keep.log = log;
        g_keep.cap = cap;
    }
    log = g_keep.log + g_keep.n;
    *log++ = op;
    memcpy(log, id, idn + 1);
    memcpy(log + idn + 1, key, kn + 1);
    g_keep.n = need;
}

// Whether the browser's last word on its room refuses a write of `len`.
int moycore_keep_refuses(uint32_t len)
{
    return g_keep.on && g_keep.known
           && (g_keep.quota < g_keep.usage || g_keep.quota - g_keep.usage < len);
}

static void keep_log(char op, const char *path)
{
    if (WR && WR->files) moycore_keep_log(op, WR->keep_dir, path);
}

extern void moy_store_unwind(void);

static void files_now(void *arg)
{
    wfiles_t *q = (wfiles_t *)arg;
    moy_files_t *f = WR ? WR->files : NULL;
    nlr_buf_t nlr;
    if (f == NULL) return;                  // q->r stays the refusal
    int gated = moy_vol_gate_enter(WR->dir);
    if (nlr_push(&nlr) == 0) {
        size_t n = strlen(q->path);
        switch (q->op) {
            case FOP_READ:
                q->r = moy_files_read(f, q->path, q->offset, q->dst, q->len);
                break;
            case FOP_WRITTEN:
                q->r = moy_files_read_written(f, (const uint8_t *)q->path, n, q->offset,
                                              q->dst, q->len);
                break;
            case FOP_WRITE:
                if (moycore_keep_refuses(q->len)) {
                    q->r = MOY_WASM_NO_ROOM;
                    break;
                }
                q->r = moy_files_write(f, (const uint8_t *)q->path, n, q->data, q->len);
                if (q->r == 0) keep_log('p', q->path);
                break;
            case FOP_ERASE:
                q->r = moy_files_erase(f, (const uint8_t *)q->path, n);
                if (q->r == 0) keep_log('d', q->path);
                break;
            default:
                q->r = moy_files_name(f, (const uint8_t *)q->path, n, q->index, q->dst, q->len);
                break;
        }
        nlr_pop();
    } else {
        moy_store_unwind();                 // a volume that raised: the refusal
    }
    moy_vol_gate_leave(gated);
}

static int32_t files_ask(wfiles_t *q)
{
    if (moy_wasm_on_vm(files_now, q) != 0) return q->op == FOP_WRITE ? MOY_WASM_FAILED : -1;
    return q->r;
}

static uint32_t hw_read(void *user, const char *name, uint32_t offset,
                        uint8_t *dst, uint32_t len)
{
    wfiles_t q = { FOP_READ, name, NULL, offset, 0, dst, len, 0 };
    (void)user;
    int32_t r = files_ask(&q);
    return r < 0 ? 0 : (uint32_t)r;
}

static int32_t hw_written(void *user, const char *path, uint32_t offset,
                          uint8_t *dst, uint32_t len)
{
    wfiles_t q = { FOP_WRITTEN, path, NULL, offset, 0, dst, len, -1 };
    (void)user;
    return files_ask(&q);
}

static int32_t hw_write(void *user, const char *path, const uint8_t *data, uint32_t len)
{
    wfiles_t q = { FOP_WRITE, path, data, 0, 0, NULL, len, MOY_WASM_FAILED };
    (void)user;
    return files_ask(&q);
}

static int32_t hw_erase(void *user, const char *path)
{
    wfiles_t q = { FOP_ERASE, path, NULL, 0, 0, NULL, 0, -1 };
    (void)user;
    return files_ask(&q);
}

static int32_t hw_list(void *user, const char *prefix, uint32_t index, uint8_t *dst,
                       uint32_t len)
{
    wfiles_t q = { FOP_LIST, prefix, NULL, 0, index, dst, len, -1 };
    (void)user;
    return files_ask(&q);
}

// The session's files opened and closed, on the VM's task, inside the gate:
// the open finishes what a power loss left.
static void files_open(const char *dir)
{
    int gated = moy_vol_gate_enter(dir);
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        WR->files = moy_files_open(dir);
        nlr_pop();
    } else {
        moy_store_unwind();
        WR->files = NULL;
    }
    moy_vol_gate_leave(gated);
    if (WR->files) moy_files_folder(dir, WR->keep_dir, sizeof(WR->keep_dir));
}

static void files_close(void)
{
    if (!WR || !WR->files) return;
    int gated = moy_vol_gate_enter(WR->dir);
    moy_files_close(WR->files);
    WR->files = NULL;
    moy_vol_gate_leave(gated);
}

// The cart's config, read on the engine's thread: the table is C's, copied in
// at run_begin and freed only after the session ends, so no VM is asked.
static const char *hw_cfg(void *user, const char *key)
{
    (void)user;
    return moycore_run_cfg(&RUN.c, key);
}

// A layer's pixels: PSRAM, the run's own, released by moy_wasm_close.
static moy_pixel *hw_layer_new(void *user, int w, int h)
{
    (void)user;
    return (moy_pixel *)wmem_calloc((size_t)w * (size_t)h, sizeof(moy_pixel));
}

static void hw_layer_free(void *user, moy_pixel *p)
{
    (void)user;
    wmem_free(p);
}

// -- the engine's callbacks, on its thread --

const char *moycore_wasm_ext_module(uint32_t i)
{
    return i < MOYCORE_EXT_COUNT ? MOYCORE_EXTS[i].module : NULL;
}

const void *moycore_wasm_ext_rows(uint32_t i, uint32_t *count)
{
    *count = i < MOYCORE_EXT_COUNT ? MOYCORE_EXTS[i].count : 0u;
    return i < MOYCORE_EXT_COUNT ? (const void *)MOYCORE_EXTS[i].rows : NULL;
}

#if MOY_WASM
// A board whose games draw straight into its panel's buffers moves the run's
// drawing at its first cover (native/moy_glass/moy_present.h, THE RUN'S
// GROUND): the import table's rows that paint the whole screen, each asking
// first. libmoy's function stays behind each.
uint16_t *moy_glass_k_cover(const uint16_t *px);
#pragma weak moy_glass_k_cover

static void (*g_cls_c)(wasm_exec_env_t, int32_t);
static void (*g_blit_c)(wasm_exec_env_t, uint32_t, uint32_t);
static void (*g_blit565_c)(wasm_exec_env_t, uint32_t);

static void cover(void)
{
    if (!WR || WR->w.items || WR->w.target != WR->w.screen) return;
    uint16_t *p = moy_glass_k_cover((const uint16_t *)RUN.c.canvas.pix);
    if (p != NULL) RUN.c.canvas.pix = (moy_pixel *)p;
}

static void x_cls(wasm_exec_env_t e, int32_t c) { cover(); g_cls_c(e, c); }
static void x_blit(wasm_exec_env_t e, uint32_t f, uint32_t p) { cover(); g_blit_c(e, f, p); }
static void x_blit565(wasm_exec_env_t e, uint32_t f) { cover(); g_blit565_c(e, f); }

static void covers(NativeSymbol *t, uint32_t n)
{
    if (moy_glass_k_cover == NULL) return;
    for (uint32_t i = 0; i < n; i++) {
        if (strcmp(t[i].symbol, "cls") == 0) {
            g_cls_c = (void (*)(wasm_exec_env_t, int32_t))t[i].func_ptr;
            t[i].func_ptr = (void *)x_cls;
        } else if (strcmp(t[i].symbol, "blit") == 0) {
            g_blit_c = (void (*)(wasm_exec_env_t, uint32_t, uint32_t))t[i].func_ptr;
            t[i].func_ptr = (void *)x_blit;
        } else if (strcmp(t[i].symbol, "blit565") == 0) {
            g_blit565_c = (void (*)(wasm_exec_env_t, uint32_t))t[i].func_ptr;
            t[i].func_ptr = (void *)x_blit565;
        }
    }
}
#endif

static int wo_runtime_up(void *user, char *err, size_t errlen)
{
    (void)user;
#if MOY_WASM
    uint32_t n = 0;
    moy_wasm_natives(&n);
    WR->natives = (NativeSymbol *)wmem_calloc(n, sizeof(NativeSymbol));
    if (!WR->natives) {
        snprintf(err, errlen, "out of memory: no PSRAM for the import table");
        return 1;
    }
    if (moy_wasm_register(WR->natives) != 0) {
        snprintf(err, errlen, "the import table did not register");
        return 1;
    }
    covers(WR->natives, n);
    if (moy_app_wasm_natives != NULL) {
        uint32_t an = 0;
        const NativeSymbol *rows = (const NativeSymbol *)moy_app_wasm_natives(&an);
        if (!moy_wasm_register_rows(APP_EXT, rows, an)) {
            snprintf(err, errlen, "the app extension's table did not register");
            return 1;
        }
        WR->app_natives = rows;
    }
    for (uint32_t i = 0; i < MOYCORE_EXT_COUNT; i++) {
        if (!moy_wasm_register_rows(MOYCORE_EXTS[i].module, MOYCORE_EXTS[i].rows,
                                    MOYCORE_EXTS[i].count)) {
            snprintf(err, errlen, "the %s table did not register", MOYCORE_EXTS[i].module);
            return 1;
        }
        WR->exts_registered = (int)i + 1;
    }
#else
    // The page's adapters read the table where it is (moy_web_natives).
    (void)err;
    (void)errlen;
#endif
    return 0;
}

static int wo_loaded(void *user, moy_wasm_module module, char *err, size_t errlen)
{
    (void)user;
    // The app extension where the run holds a grant, then Moybyte's own the
    // cart declares.
    moy_wasm_ext x[1 + MOYCORE_EXT_COUNT];
    uint32_t nx = app_ext(&x[0]);
    uint32_t nall = nx + moycore_wasm_exts(WR->exts, x + nx);
#if MOY_WASM
    const uint8_t *head = moycore_whead;
    size_t head_len = moycore_whead_len;
    if (moy_wasm_check_ext(module, head, head_len, moycore_wpages, x, nall, err, errlen))
        return 1;
#else
    const uint8_t *head = module->bytes;
    size_t head_len = module->size;
    if (moy_wasm_check_bytes_ext(module->bytes, module->size, moycore_wpages, x, nall, err,
                                 errlen))
        return 1;
#endif
    // Each import from the extension against the run's grant, named when its
    // role is not one the cart's permissions name.
#if MOYCORE_APP
    return nx && moy_app_wasm_admit != NULL
               ? moy_app_wasm_admit(&WR->app, head, head_len, err, errlen) : 0;
#else
    (void)nx;
    (void)head;
    (void)head_len;
    return 0;
#endif
}

static int wo_bound(void *user, moy_wasm_env env, char *err, size_t errlen)
{
    (void)user;
#if MOY_WASM
    if (moy_wasm_open(&WR->w, &RUN.c.con, env) != 0) {
        snprintf(err, errlen, "a hook is missing");
        return 1;
    }
#else
    // The binding the page's adapters call the table with.
    (void)err;
    (void)errlen;
    moy_wasm_bind(&WR->w, &RUN.c.con);
    env->binding = &WR->w;
#endif
    return 0;
}

#if MOY_WASM
static uint32_t no_ring(const uint8_t *pcm, uint32_t n)
{
    (void)pcm;
    (void)n;
    return 0;
}

#if MOY_AUDIO_SND
// The lanes' run's stream: one set of lanes, so one stream they write.
static int lanes_snd;

static uint32_t lanes_write(const uint8_t *pcm, uint32_t n)
{
    return moy_audio_snd(lanes_snd, pcm, n);
}

static void lanes_mute(void)
{
    moy_audio_snd_mute(lanes_snd);
}
#endif

// The cart's timed lanes, once _init has returned (moy_wasm_session.h): the
// audio lane fills the run's own `snd` ring, which a struck lane mutes.
static int lanes_start(char *err, size_t errlen)
{
    moy_wasm_tlane_sink_t sink = {no_ring, NULL};
#if MOY_AUDIO_SND
    if (WR->snd) {
        lanes_snd = WR->snd;
        sink.write = lanes_write;
        sink.mute = lanes_mute;
    }
#endif
    lanes_take();
    WR->tl = 1;
    return moy_wasm_tlanes_start(WR->w.env, &sink, err, errlen) < 0;
}
#endif

#if MOY_WASM
// A responsive app's exported `_layout(w, h, fs)` (docs/app_api_v1.md §3)
// with WR->layout: WR->has_layout says whether the module exports one, of
// three i32 parameters and no result. Called outside libmoy's hook brackets,
// as `_layout` draws nothing: the target between hooks is the screen.
static int call_layout(char *err, size_t errlen)
{
    wasm_module_inst_t inst = WR->w.inst;
    wasm_function_inst_t fn = wasm_runtime_lookup_function(inst, "_layout");
    WR->has_layout = fn && wasm_func_get_param_count(fn, inst) == 3
                     && wasm_func_get_result_count(fn, inst) == 0;
    if (!WR->has_layout) return 0;
    uint32_t argv[3];
    memcpy(argv, WR->layout, sizeof argv);
    if (wasm_runtime_call_wasm(WR->w.env, fn, 3, argv)) return 0;
    if (WR->w.quitting) {                   // quit() is an ending, not a failure
        wasm_runtime_clear_exception(inst);
        return 0;
    }
    const char *msg = wasm_runtime_get_exception(inst);
    snprintf(err, errlen, "%s", msg ? msg : "the cart trapped");
    return 1;
}
#endif

// The event world's part of the tick, around the cart's _update
// (moycore_world_wasm.h): nothing for a run that opened none.
static void world_begin(float dt)
{
#if MOYCORE_WORLD
    if (RUN.world != NULL) moycore_world_begin(RUN.world, dt);
#else
    (void)dt;
#endif
}

static int world_step(char *err, size_t errlen)
{
#if MOYCORE_WORLD
    if (RUN.world != NULL && !WR->w.quitting) return mw_tick(RUN.world, &WR->w, err, errlen);
#endif
    (void)err;
    (void)errlen;
    return 0;
}

static int wo_call(void *user, int what, float dt, char *err, size_t errlen)
{
    (void)user;
#if MOY_WASM
    if (what == WCALL_LAYOUT) return call_layout(err, errlen);
    if (what == WCALL_INIT) {
        if (moy_wasm_init(&WR->w, err, errlen) != 0) return 1;
        return lanes_start(err, errlen);
    }
    if (what == WCALL_UPDATE) {
        world_begin(dt);
        return moy_wasm_update(&WR->w, dt, err, errlen) || world_step(err, errlen);
    }
    mx_backdrop(&WR->w);
#if MOY_WASM
    if (RUN.c.con.has_bg && moy_glass_k_cover != NULL) cover();
#endif
    return moy_wasm_draw(&WR->w, err, errlen);
#else
    // The page's engine calls the cart's three hooks alone: no `_layout`.
    if (what == WCALL_LAYOUT) {
        WR->has_layout = 0;
        return 0;
    }
    // The page calls the export; the binding brackets the call. A trap the
    // binding raised names itself; anything else the cart threw (an
    // unreachable, an access outside its memory) is the engine's message.
    int hook = what == WCALL_INIT ? MOY_WASM_INIT
             : what == WCALL_UPDATE ? MOY_WASM_UPDATE : MOY_WASM_DRAW;
    if (hook == MOY_WASM_UPDATE) world_begin(dt);
    if (hook == MOY_WASM_DRAW) mx_backdrop(&WR->w);
    moy_wasm_begin(&WR->w, hook);
    err[0] = 0;
    int threw = moy_wasm_session_export(hook, dt, err, errlen);
    if (!moy_wasm_end(&WR->w, threw)) return hook == MOY_WASM_UPDATE ? world_step(err, errlen) : 0;
    const char *trap = moy_wasm_trapped(&WR->w);
    if (trap) snprintf(err, errlen, "%s", trap);
    else if (!err[0]) snprintf(err, errlen, "the cart trapped");
    return 1;
#endif
}

static void wo_unbound(void *user)
{
    (void)user;
#if MOY_WASM
    if (WR->tl) moy_wasm_tlanes_stop();
    // The runtime outlives this session where another is open: the import
    // table's registration from this run's storage goes now.
    if (WR->natives) wasm_runtime_unregister_natives(MOY_WASM_MODULE, WR->natives);
    if (WR->app_natives) wasm_runtime_unregister_natives(APP_EXT, WR->app_natives);
    for (int i = 0; i < WR->exts_registered; i++)
        wasm_runtime_unregister_natives(MOYCORE_EXTS[i].module,
                                        (NativeSymbol *)MOYCORE_EXTS[i].rows);
#endif
    moy_wasm_close(&WR->w);
}

#if MOY_AUDIO_SND
// The cart's samples, from the engine's thread into its run's stream.
static uint32_t wo_snd(void *user, const uint8_t *pcm, uint32_t n)
{
    return moy_audio_snd((int)(intptr_t)user, pcm, n);
}
#endif

static const moy_wasm_ops WASM_OPS = {
    NULL, wo_runtime_up, wo_loaded, wo_bound, wo_call, wo_unbound,
};

#if MOY_WASM
// The cart's par items on the session's lanes, from the engine's thread.
static int wo_lane_go(void *user, int lane, void (*work)(void *), void *job)
{
    (void)user;
    return moy_wasm_session_lane_go(lane, work, job);
}

static void wo_lane_wait(void *user, int lane)
{
    (void)user;
    moy_wasm_session_lane_wait(lane);
}

// The frame hand-off (libmoy/moy_wasm.h's `frame`): while the board says it
// can show a frame from the cart's memory (take_frames), every blit of a
// layout it takes leaves its frame there, owed, and the canvas is written only
// when something needs it -- a verb over it, a settle, or the cart's next
// hook. On the engine's thread, so it only answers. TAKE_565 and TAKE_PALETTE
// are the two layouts: blit565's words, and blit's indices with their colours.
#define TAKE_565 MOYCORE_TAKE_565
#define TAKE_PALETTE MOYCORE_TAKE_PALETTE

static int wo_frame(void *user, const uint8_t *pixels, const moy_pixel *lut)
{
    (void)user;
    (void)pixels;
    return WR->take & (lut ? TAKE_PALETTE : TAKE_565);
}
#endif // MOY_WASM

// A trap ends the run, and the frame it interrupted is never presented: the
// canvas is cleared before the console paints its report over it, and the
// last frame shown is not shown again over the report.
static void wasm_trapped(void)
{
    WR->dead = 1;
    WR->w.kept = NULL;
    moy_reset_state(&RUN.c.canvas);
    moy_cls(&RUN.c.canvas, 0);
}

int moycore_wasm_begin(const char *path, const char *sha, const char *dir,
                       const char *writable, size_t writable_len,
                       int swapped, int allow_unsigned, int interp, uint32_t ring,
                       const struct moy_app_run *app, const int32_t *layout,
                       uint32_t exts, char *err, size_t errlen)
{
    if (WR) {
        wrun_free(WR);
        WR = NULL;
    }
    moy_wasm_session_use(NULL);         // another run's session is not this one's
    if ((WR = (wrun_t *)wmem_calloc(1, sizeof(wrun_t))) == NULL) {
        snprintf(err, errlen, "out of memory: no PSRAM for the cart's run state");
        return 1;
    }
    WR->w.read = hw_read;
    WR->w.wire_swapped = swapped;
    WR->exts = exts;
#if MOYCORE_APP
    if (app) WR->app = *app;
#endif
    moy_proc_bind(moycore_RUN.proc, &WR->w, app);
    // The manifest's "writable" entries, NUL-separated as Python joined them,
    // and two NULs to end libmoy's list.
    if (writable_len) {
        WR->writable = (char *)wmem_calloc(writable_len + 2, 1);
        if (!WR->writable) {
            snprintf(err, errlen, "out of memory: no PSRAM for the cart's run state");
            return 1;
        }
        memcpy(WR->writable, writable, writable_len);
        // A folder grant rides the list (moy_files.h, A FOLDER GRANT).
        if (dir) moy_files_mounts_take(dir, WR->writable, writable_len);
        WR->w.writable = WR->writable;
    }
    WR->w.written = hw_written;
    WR->w.write = hw_write;
    WR->w.erase = hw_erase;
    WR->w.list = hw_list;
#if MOY_WASM
    WR->w.frame = wo_frame;
    WR->w.lanes = moy_wasm_session_lanes();
    WR->w.lane_go = wo_lane_go;
    WR->w.lane_wait = wo_lane_wait;
    WR->w.lane_stack = MOY_WASM_EXEC_STACK;
#endif
#if MOY_AUDIO_SND
    // The run's own stream, as deep as the manifest's "audio_ring" asks
    // (moy_audio_snd.h), a depth outside the range being the default; one the
    // RINGS row refuses (or a seventh) leaves `snd` to the binding's clock,
    // silent.
    if (ring < MOY_AUDIO_SND_MIN || ring > MOY_AUDIO_SND_MAX) ring = 0;
    int sid = moy_audio_snd_open(ring);
    if (sid > 0) {
        WR->snd = sid;
        WR->w.snd = wo_snd;
        WR->w.snd_user = (void *)(intptr_t)sid;
    }
#else
    (void)ring;
#endif
    snprintf(WR->dir, sizeof(WR->dir), "%s", dir);
    files_open(WR->dir);
    RUN.c.con.host.cfg = hw_cfg;
    RUN.c.con.host.layer_new = hw_layer_new;
    RUN.c.con.host.layer_free = hw_layer_free;
    // The linear memory the manifest declares, which the engine reads the
    // module into so the memory can take the block back; a declaration past
    // any board's PSRAM holds nothing and is refused at the check.
    uint32_t memory = moycore_wpages <= 1024 ? moycore_wpages * 65536u : 0;
    if (moy_wasm_session_open(path, sha, memory, allow_unsigned, interp, &WASM_OPS,
                              err, errlen) != 0) {
        files_close();
        return 1;
    }
    WR->sess = moy_wasm_session_current();
    RUN.wasm = 1;
    moycore_run_tick_begin();
    // The runaway watch (moy_play.h) holds `_layout` and `_init` to its
    // budget: the caller waits here and feeds no task watchdog.
    moy_play_watch_open();
    int rc = 0;
    if (layout) {
        memcpy(WR->layout, layout, sizeof WR->layout);
        rc = moy_wasm_session_call(WCALL_LAYOUT, 0.0f, err, errlen);
    }
    if (rc == 0) {
        rc = moy_wasm_session_call(WCALL_INIT, 0.0f, err, errlen);
    }
    if (moy_play_watch_shut(err, errlen)) {
        rc = 1;
    }
    if (rc != 0) {
        wasm_trapped();
        return 1;
    }
    return 0;
}

int moycore_wasm_layout(int32_t w, int32_t h, int32_t fs, char *err, size_t errlen)
{
    if (!WR || WR->dead) {
        snprintf(err, errlen, "the cart is not running");
        return -1;
    }
    WR->layout[0] = w;
    WR->layout[1] = h;
    WR->layout[2] = fs;
    moy_wasm_session_use(WR->sess);
    if (moy_wasm_session_call(WCALL_LAYOUT, 0.0f, err, errlen) != 0) {
        wasm_trapped();
        return -1;
    }
    return WR->has_layout;
}

int moycore_wasm_tick_c(float dt, int draw, char *err, size_t errlen)
{
    uint32_t t0 = (uint32_t)mp_hal_ticks_us(), t1;
    if (!WR || WR->dead) {
        snprintf(err, errlen, "the cart is not running");
        return 1;
    }
    moy_wasm_session_use(WR->sess);
    if (moy_wasm_session_call(WCALL_UPDATE, dt, err, errlen) != 0) {
        wasm_trapped();
        return 1;
    }
    t1 = (uint32_t)mp_hal_ticks_us();
    // quit() ends the cart where it stands (moy-spec SPEC.md 16.4).
    if (draw && !WR->w.quitting
        && moy_wasm_session_call(WCALL_DRAW, 0.0f, err, errlen) != 0) {
        wasm_trapped();
        return 1;
    }
    moycore_run_set_split(t1 - t0, draw ? (uint32_t)mp_hal_ticks_us() - t1 : 0);
    return 0;
}

void moycore_wasm_end(void)
{
    if (RUN.wasm && WR) {
        moy_wasm_session_use(WR->sess);
        moy_wasm_session_close();
    }
    RUN.wasm = 0;
    if (WR) {
        wrun_free(WR);
        WR = NULL;
    }
}

int moycore_wasm_cart(const moycore_open_c_t *o, int *cause, char *err, size_t n)
{
    const moy_play_module_t *m = o->m;
    const char *base = strrchr(m->main, '/');
    base = base != NULL ? base + 1 : m->main;
    *cause = m->chip && m->interp ? MOY_PLAY_INTERP_MISSING : MOY_PLAY_INTERP_NONE;
    uint8_t *head = NULL;
    size_t head_len = 0;
    if (moy_play_head(m->main, &head, &head_len) != 0) {
        snprintf(err, n, "refused: this cart's %s is not on this console", base);
        return 1;
    }
    char sha[65];
    if (!m->interp && moy_play_sha(m->main, sha) != 0) {
        moy_kfree(head);
        snprintf(err, n, "refused: %s would not read", base);
        return 1;
    }
    // The scenes of a run that read its world from its folder, for its
    // moybyte.scenes and moybyte.world imports (moycore_files.h, THE RUN'S WORLD).
    if (moycore_RUN.c.world && (o->exts & (MOYCORE_EXT_SCENES | MOYCORE_EXT_WORLD)) && o->dir != NULL
        && moycore_files_scenes(o->dir) != 0) {
        moy_kfree(head);
        snprintf(err, n, "out of memory: no room for the scenes");
        return 1;
    }
    moycore_whead = head;
    moycore_whead_len = head_len;
    moycore_wpages = o->pages;
    int rc = moycore_wasm_begin(m->module, m->interp ? NULL : sha, o->dir, o->writable,
                                o->writable_len, o->swapped, o->allow_unsigned, m->interp,
                                o->ring, o->app, o->layout, o->exts, err, n);
    int why = rc != 0 && !m->interp && !moycore_wasm_ran() ? moy_play_retry(err) : 0;
    if (rc != 0 && !m->interp && moy_kernel_say != NULL) {
        // What this console said of its module, whichever way the run goes on.
        char line[224];
        snprintf(line, sizeof(line), "PLAY module: %.48s: %.150s", base, err);
        moy_kernel_say(line);
    }
    if (why != MOY_PLAY_INTERP_NONE) {
        // This console cannot use the module the cart carries for it: the
        // cart plays on the interpreter, as with no module at all.
        *cause = why;
        rc = moycore_wasm_begin(m->main, NULL, o->dir, o->writable, o->writable_len, o->swapped,
                                o->allow_unsigned, 1, o->ring, o->app, o->layout, o->exts,
                                err, n);
    }
    moycore_whead = NULL;
    moycore_whead_len = 0;
    moy_kfree(head);
    return rc;
}

#endif // MOYCORE_WASM

// wasm_open(cart_dir, main, pages, chip, format, wire_swapped,
//           allow_unsigned=False, writable=None, ring=0, app=None, layout=None,
//           exts=0)
//           -> None, or the refusal or trap as text
//
// After run_begin(..., vm=False): open the cart in `cart_dir` on the engine
// (moycore_wasm_cart): the module this console loads, named for its `chip`
// and compiled-code `format` (moy_play.h's moy_play_cart_module; None for an
// engine with no compiled tier, which runs main.wasm at its full speed),
// checked against `main`'s head and the manifest's `pages` before its memory
// exists and refused unless its key names main.wasm's sha256; main.wasm on
// the interpreter where there is no such module or this console refuses it
// (wasm_interp() says why). `cart_dir` is the only folder `read` sees;
// `wire_swapped` says the canvas stores its words byte-swapped, which a
// palette blit must match. `allow_unsigned` is the cart's consent
// (app_perms.run_admits_unsigned): true lets an AOT module with no signature
// load (moy_wasm_session.h). `writable` is the manifest's "writable" entries
// joined by NUL characters (moy-spec SPEC.md 16.12; the cart's files are
// moy_files', above). `ring` is the manifest's "audio_ring", the depth of
// `snd`'s queue in frames (0: moy-spec's 2,048). `app` is the app's run
// (moycore_app_run), which the run holds for its imports from the app
// extension and its load's grant check, or None for none. `layout`, a
// responsive app's (w, h, fs), is what its exported `_layout` hears before
// _init. `exts` is the Moybyte extensions the manifest declares, by
// moycore_wasm_ext.h's bits (lua_ext.wasm_exts): their modules' imports are
// the cart's to make. A refusal or a trap closes nothing -- close() does.
#if MOYCORE_WASM
static int s_cause;
#endif

static mp_obj_t mod_wasm_open(size_t n_args, const mp_obj_t *a)
{
    if (!RUN.open || RUN.L || RUN.wasm)
        mp_raise_msg(&mp_type_RuntimeError,
                     MP_ERROR_TEXT("moycore: wasm_open wants a run begun with vm=False"));
#if MOYCORE_WASM
    char err[192];
    size_t wlen = 0, mn = 0;
    const char *dir = mp_obj_str_get_str(a[0]);
    const char *main = a[1] == mp_const_none ? NULL : mp_obj_str_get_data(a[1], &mn);
    const char *chip = a[3] == mp_const_none ? NULL : mp_obj_str_get_str(a[3]);
    const char *format = a[4] == mp_const_none ? NULL : mp_obj_str_get_str(a[4]);
    moy_play_module_t m;
    s_cause = MOY_PLAY_INTERP_NONE;
    if (!moy_play_cart_module(dir, main, mn, chip, format, &m)) {
        snprintf(err, sizeof(err), "refused: this cart's %.*s is not on this console",
                 (int)(main != NULL ? mn : 9), main != NULL ? main : "main.wasm");
        return mp_obj_new_str(err, strlen(err));
    }
    int32_t lay[3];
    const int32_t *layout = NULL;
    if (n_args > 10 && a[10] != mp_const_none) {
        size_t nl = 0;
        mp_obj_t *l = NULL;
        mp_obj_get_array(a[10], &nl, &l);
        if (nl != 3)
            mp_raise_ValueError(MP_ERROR_TEXT("moycore: wasm_open's layout is (w, h, fs)"));
        for (int i = 0; i < 3; i++) lay[i] = (int32_t)mp_obj_get_int(l[i]);
        layout = lay;
    }
    mp_int_t ring = n_args > 8 && a[8] != mp_const_none ? mp_obj_get_int(a[8]) : 0;
    moycore_open_c_t o = {
        .m = &m,
        .pages = (uint32_t)mp_obj_get_int(a[2]),
        .dir = dir,
        .writable = n_args > 7 && a[7] != mp_const_none ? mp_obj_str_get_data(a[7], &wlen) : NULL,
        .swapped = mp_obj_is_true(a[5]),
        .allow_unsigned = n_args > 6 && mp_obj_is_true(a[6]),
        .ring = ring > 0 ? (uint32_t)ring : 0u,
        .app = moycore_app_run(n_args > 9 ? a[9] : mp_const_none),
        .layout = layout,
        .exts = n_args > 11 ? (uint32_t)mp_obj_get_int(a[11]) : 0u,
    };
    o.writable_len = wlen;
    int rc = moycore_wasm_cart(&o, &s_cause, err, sizeof(err));
    if (rc) return mp_obj_new_str(err, strlen(err));
    return mp_const_none;
#else
    (void)n_args;
    (void)a;
    mp_raise_msg(&mp_type_RuntimeError,
                 MP_ERROR_TEXT("moycore: this build has no wasm engine"));
#endif
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moycore_wasm_open_obj, 6, 12, mod_wasm_open);

// wasm_interp() -> why the last wasm_open's run is on the interpreter on a
// console with a compiled tier: "missing" (no module for this console),
// "unsigned" (one with no signature and no consent to run it), "firmware"
// (one calling a helper this firmware lacks); None when it is not.
#if MOYCORE_WASM
mp_obj_t moy_play_interp_obj(int why);     // modmoy_play.c
#endif

static mp_obj_t mod_wasm_interp(void)
{
#if MOYCORE_WASM
    return moy_play_interp_obj(s_cause);
#else
    return mp_const_none;
#endif
}
MP_DEFINE_CONST_FUN_OBJ_0(moycore_wasm_interp_obj, mod_wasm_interp);

// files_keep(on): the page's keeper is listening, or not (the browser's,
// firmware/web_runner/carts_link.py); turning it off drops the log.
static mp_obj_t mod_files_keep(mp_obj_t on)
{
#if MOYCORE_WASM
    g_keep.on = mp_obj_is_true(on);
    if (!g_keep.on) {
        moy_kfree(g_keep.log);
        g_keep.log = NULL;
        g_keep.n = g_keep.cap = 0;
        g_keep.known = 0;
    }
#else
    (void)on;
#endif
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_1(moycore_files_keep_obj, mod_files_keep);

// files_room(usage, quota): the browser's last word on its store's room.
static mp_obj_t mod_files_room(mp_obj_t usage, mp_obj_t quota)
{
#if MOYCORE_WASM
    g_keep.usage = (uint64_t)mp_obj_get_float(usage);
    g_keep.quota = (uint64_t)mp_obj_get_float(quota);
    g_keep.known = 1;
#else
    (void)usage;
    (void)quota;
#endif
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_2(moycore_files_room_obj, mod_files_room);

// files_kept() -> [(op, cart, key), ...]: the writes ("wput") and erases
// ("wdel") made since the last call, oldest first, for the keeper to make
// durable.
static mp_obj_t mod_files_kept(void)
{
    mp_obj_t out = mp_obj_new_list(0, NULL);
#if MOYCORE_WASM
    size_t i = 0;
    while (i < g_keep.n) {
        const char *id = g_keep.log + i + 1;
        const char *key = id + strlen(id) + 1;
        mp_obj_t t[3] = {
            mp_obj_new_str(g_keep.log[i] == 'p' ? "wput" : "wdel", 4),
            mp_obj_new_str(id, strlen(id)),
            mp_obj_new_str(key, strlen(key)),
        };
        mp_obj_list_append(out, mp_obj_new_tuple(3, t));
        i = (size_t)(key + strlen(key) + 1 - g_keep.log);
    }
    g_keep.n = 0;
#endif
    return out;
}
MP_DEFINE_CONST_FUN_OBJ_0(moycore_files_kept_obj, mod_files_kept);

// wasm_quit() -> whether the cart called quit(): it ended itself, and the
// run must not call it again.
static mp_obj_t mod_wasm_quit(void)
{
#if MOYCORE_WASM
    return mp_obj_new_bool(RUN.wasm && WR && WR->w.quitting);
#else
    return mp_const_false;
#endif
}
MP_DEFINE_CONST_FUN_OBJ_0(moycore_wasm_quit_obj, mod_wasm_quit);

// Whether the run's module is open: it loaded, and its _init was called. A
// refusal before that point leaves the run free for another open (a module
// this console cannot use, retried on the interpreter); an error after it is
// the cart's own, a trap in its code, and nothing retries it.
int moycore_wasm_ran(void)
{
    return RUN.wasm;
}

// wasm_table() -> this console's import table (libmoy's moy_wasm_natives),
// every function a compiled cart may import from "moy", as its WAMR
// signature by its name (None for a row with none): what the Player holds a
// module's imports to, by name and type, before it loads one, which
// wasm_missing reads in C (moycore_imports.h). {} in a build with no wasm
// engine.
static mp_obj_t mod_wasm_table(void)
{
#if MOYCORE_WASM
    uint32_t n = 0;
    const NativeSymbol *rows = moy_wasm_natives(&n);
    mp_obj_t d = mp_obj_new_dict(n);
    for (uint32_t i = 0; i < n; i++)
        mp_obj_dict_store(d, mp_obj_new_str(rows[i].symbol, strlen(rows[i].symbol)),
                          rows[i].signature
                              ? mp_obj_new_str(rows[i].signature, strlen(rows[i].signature))
                              : mp_const_none);
    return d;
#else
    return mp_obj_new_dict(0);
#endif
}
MP_DEFINE_CONST_FUN_OBJ_0(moycore_wasm_table_obj, mod_wasm_table);

// wasm_missing(folder, main) -> None, or (absent, retyped): what the module
// `main` of the cart in `folder` imports from "moy" that this console's table
// lacks, and what it holds at another type, each a list of names in the
// order the module declares them (moycore_imports.h), read from the
// module's head (moy_play_head) in C. None when nothing is missing, there is
// no module to read, or the build has no wasm engine: the load then answers
// for itself. What the Player refuses a compiled cart for before its launch.
static mp_obj_t mod_wasm_missing(mp_obj_t folder, mp_obj_t main)
{
#if MOYCORE_WASM
    char path[288];
    int pn = snprintf(path, sizeof path, "%s/%s", mp_obj_str_get_str(folder),
                      mp_obj_str_get_str(main));
    uint8_t *head = NULL;
    size_t n = 0;
    if (pn <= 0 || (size_t)pn >= sizeof path || moy_play_head(path, &head, &n) != 0) {
        return mp_const_none;
    }
    uint32_t rows_n = 0;
    const NativeSymbol *rows = moy_wasm_natives(&rows_n);
    char out[512];
    int found = moycore_wasm_missing(head, n, rows, rows_n, out, sizeof out);
    moy_kfree(head);
    if (found == 0) {
        return mp_const_none;
    }
    mp_obj_t absent = mp_obj_new_list(0, NULL), retyped = mp_obj_new_list(0, NULL);
    for (size_t at = 0; found-- > 0;) {
        size_t l = strlen(out + at + 1);
        mp_obj_list_append(out[at] == 'A' ? absent : retyped,
                           mp_obj_new_str(out + at + 1, l));
        at += l + 2;
    }
    mp_obj_t t[2] = { absent, retyped };
    return mp_obj_new_tuple(2, t);
#else
    (void)folder;
    (void)main;
    return mp_const_none;
#endif
}
MP_DEFINE_CONST_FUN_OBJ_2(moycore_wasm_missing_obj, mod_wasm_missing);

// take_frames(on, palette=True) -- whether the current compiled run's blits
// leave their frames in its memory for the board to show
// (frame/frame_presented) instead of writing the canvas: blit565's when
// `on`, and blit's too unless `palette` is false, for a board that cannot
// show a palette frame. Each run's own, off until it is asked.
static mp_obj_t mod_take_frames(size_t n_args, const mp_obj_t *a)
{
#if MOY_WASM
    int take = 0;
    if (mp_obj_is_true(a[0])) {
        take = TAKE_565;
        if (n_args < 2 || mp_obj_is_true(a[1])) take |= TAKE_PALETTE;
    }
    if (WR) WR->take = take;
#else
    (void)n_args;
    (void)a;
#endif
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moycore_take_frames_obj, 1, 2, mod_take_frames);

// frame(lut_out) -> the owed frame as a memoryview into the cart's memory, or
// None. W x H bytes are blit's indices, whose 256 wire colours are copied into
// `lut_out` (512 bytes); 2 x W x H bytes are blit565's little-endian words.
// Valid until the cart's next hook, which the board fences.
//
// The view is ONE object, re-aimed at every owed frame: it is asked for on
// every frame the cart draws, and it outlives nothing -- a frame is shown or
// settled before the cart's next hook. It lives outside the heap, like the
// memory it points into.
#if MOY_WASM
static mp_obj_array_t g_frame_view;
#endif
static mp_obj_t mod_frame(mp_obj_t lut_out)
{
#if MOY_WASM
    const moy_pixel *lut = NULL;
    const uint8_t *px = (RUN.wasm && WR) ? moy_wasm_frame(&WR->w, &lut) : NULL;
    if (!px) return mp_const_none;
    size_t n = (size_t)RUN.c.canvas.w * (size_t)RUN.c.canvas.h;
    if (lut) {
        size_t len = 0;
        uint8_t *out = (uint8_t *)moycore_buf_w(lut_out, &len);
        if (len < 256 * sizeof(moy_pixel))
            mp_raise_ValueError(MP_ERROR_TEXT("frame: palette buffer too small"));
        memcpy(out, lut, 256 * sizeof(moy_pixel));
    } else {
        n *= 2;
    }
    mp_obj_array_t *v = &g_frame_view;
    v->base.type = &mp_type_memoryview;
    v->typecode = 'B';
    v->free = 0;                     // a memoryview's offset into its buffer
    v->len = n;
    v->items = (void *)px;
    return MP_OBJ_FROM_PTR(v);
#else
    (void)lut_out;
    return mp_const_none;
#endif
}
MP_DEFINE_CONST_FUN_OBJ_1(moycore_frame_obj, mod_frame);

// frame_kept() -> whether the binding still holds a frame the canvas lacks, in
// the copy frame_presented named: the last frame shown, which no blit has
// replaced and no verb has written into the canvas since.
static mp_obj_t mod_frame_kept(void)
{
#if MOY_WASM
    return mp_obj_new_bool(RUN.wasm && WR && WR->w.kept != NULL);
#else
    return mp_const_false;
#endif
}
MP_DEFINE_CONST_FUN_OBJ_0(moycore_frame_kept_obj, mod_frame_kept);

// frame_settle() -- write the frame the canvas lacks into it now, as the blit
// would have: the owed one, or the last one shown from the copy
// frame_presented named. For anything about to draw on the canvas, or read
// it, while the frame is still the cart's or the board's. A kept frame is
// handed back as owed so the binding's own settle writes it, in the layout
// and with the colours of the blit that made it.
static mp_obj_t mod_frame_settle(void)
{
    moycore_wasm_settle();
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_0(moycore_frame_settle_obj, mod_frame_settle);

#if MOYCORE_WASM && MOY_WASM
// A compiled app's canvas draw (native/moy_uitree/moy_uitree_wasm.c): its
// exported `_uitree_draw(node, x, y, w, h)`, called inside the frame the
// module's own uitree_frame runs. 1 drawn, 0 the module exports none, -1 it
// trapped: the trap stays on the module, so the call that ran the frame ends
// in it. runtime/host/moyhost_wasm.c's is the host's twin.
int moycore_ui_draw_call(int32_t node, int32_t x, int32_t y, int32_t w, int32_t h);
int moycore_ui_draw_call(int32_t node, int32_t x, int32_t y, int32_t w, int32_t h)
{
    if (!RUN.wasm || !WR || WR->w.items) return 0;
    wasm_module_inst_t inst = WR->w.inst;
    wasm_function_inst_t fn = wasm_runtime_lookup_function(inst, "_uitree_draw");
    if (!fn || wasm_func_get_param_count(fn, inst) != 5 || wasm_func_get_result_count(fn, inst) != 0) return 0;
    uint32_t argv[5] = {(uint32_t)node, (uint32_t)x, (uint32_t)y, (uint32_t)w, (uint32_t)h};
    return wasm_runtime_call_wasm(WR->w.env, fn, 5, argv) ? 1 : -1;
}

// A compiled app's canvas keys= (native/moy_uitree/moy_uitree_wasm.c): its
// exported `_uitree_keys(node)`, called before the frame while that canvas
// holds focus. 1 it took the keys, 0 it left them or exports none, -1 it
// trapped. runtime/host/moyhost_wasm.c's is the host's twin.
int moycore_ui_keys_call(int32_t node);
int moycore_ui_keys_call(int32_t node)
{
    if (!RUN.wasm || !WR || WR->w.items) return 0;
    wasm_module_inst_t inst = WR->w.inst;
    wasm_function_inst_t fn = wasm_runtime_lookup_function(inst, "_uitree_keys");
    if (!fn || wasm_func_get_param_count(fn, inst) != 1 || wasm_func_get_result_count(fn, inst) != 1) return 0;
    uint32_t argv[1] = {(uint32_t)node};
    if (!wasm_runtime_call_wasm(WR->w.env, fn, 1, argv)) return -1;
    return argv[0] != 0;
}
#endif

// The canvas a compiled app's page draws on (native/moy_ui/moy_ui_run.h):
// the run's draw target, an owed or kept frame on the screen written in
// first, as libmoy's own verbs settle it before they draw. NULL with no
// compiled run, or inside one of par's items, which reach no import.
#if __has_include("moy_wasm_session.h") && __has_include("wasm_export.h")
#include "moy_wasm_session.h"
#else
int moy_wasm_tlane_here(void);
#endif
#pragma weak moy_wasm_tlane_here
void *moycore_ui_target(void);
void *moycore_ui_target(void)
{
#if MOYCORE_WASM
    if (!RUN.wasm || !WR || WR->w.items) return NULL;
#if MOY_WASM
    if (moy_wasm_tlane_here != NULL && moy_wasm_tlane_here()) return NULL;
#endif
    moy_wasm *w = &WR->w;
#if MOY_WASM
    if (w->target == w->screen && (w->owed || w->kept)) {
        if (!w->owed) {
            w->owed = w->kept;
            w->kept = NULL;
        }
        moy_wasm_settle(w);
    }
#endif
    return w->target;
#else
    return NULL;
#endif
}

// frame_presented(kept=None, off=0) -- the board has shown the owed frame.
// `kept[off:]` is its copy of the frame, byte for byte, alive until the next
// blit; the canvas is written from it if the cart draws on the screen before
// then. None says the board wrote the frame into the canvas itself.
static mp_obj_t mod_frame_presented(size_t n_args, const mp_obj_t *a)
{
#if MOY_WASM
    const uint8_t *kept = NULL;
    if (n_args > 0 && a[0] != mp_const_none) {
        size_t len = 0;
        size_t off = n_args > 1 ? (size_t)mp_obj_get_int(a[1]) : 0;
        const uint8_t *b = (const uint8_t *)moycore_buf_r(a[0], &len);
        size_t need = (size_t)RUN.c.canvas.w * (size_t)RUN.c.canvas.h;
        if (WR && WR->w.frame_565) need *= 2;
        if (off > len || len - off < need)
            mp_raise_ValueError(MP_ERROR_TEXT("frame_presented: copy too small"));
        kept = b + off;
    }
    if (RUN.wasm && WR) moy_wasm_presented(&WR->w, kept);
#else
    (void)n_args;
    (void)a;
#endif
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moycore_frame_presented_obj, 0, 2,
                                    mod_frame_presented);

// The same hand-off for the kernel's front (moycore_lua.h).
void moycore_wasm_take(int take)
{
#if MOY_WASM
    if (WR) WR->take = take & (TAKE_565 | TAKE_PALETTE);
#else
    (void)take;
#endif
}

const uint8_t *moycore_wasm_owed(const uint16_t **lut, bool *kept)
{
    *lut = NULL;
    *kept = false;
#if MOY_WASM
    if (!RUN.wasm || !WR) return NULL;
    *kept = WR->w.kept != NULL;
    const moy_pixel *l = NULL;
    const uint8_t *px = moy_wasm_frame(&WR->w, &l);
    *lut = (const uint16_t *)l;
    return px;
#else
    return NULL;
#endif
}

void moycore_wasm_presented(const uint8_t *kept)
{
#if MOY_WASM
    if (RUN.wasm && WR) moy_wasm_presented(&WR->w, kept);
#else
    (void)kept;
#endif
}

void moycore_wasm_settle(void)
{
#if MOY_WASM
    if (RUN.wasm && WR) {
        if (!WR->w.owed && WR->w.kept) {
            WR->w.owed = WR->w.kept;
            WR->w.kept = NULL;
        }
        moy_wasm_settle(&WR->w);
    }
#endif
}
