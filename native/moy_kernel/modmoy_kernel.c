// The kernel's two small bindings (moy_kernel.c has the design):
//
//   moy_kernel.boot_ok()           the console painted its first frame
//   moy_kernel.boot_failed(text)   what the console's failed boot said
//   moy_kernel.mode()              'start', 'safe' or 'repl'
//   moy_kernel.test(kind)          DEV: 'vm_start' or 'heap' on the next boot; restarts
//   moy_kernel.build()             this image: its ELF's SHA-256's first four bytes
//   moy_kernel.feed()              a console's frame or a Zero's turn: feeds the task watchdog (#160)
//   moy_kernel.rest()              the frame loop ended: nothing feeds it now
//   moy_kernel.watchdog([reset])   (armed, timeout_ms, max_gap_ms, frames)
//   moy_kernel.kstop(n)            DEV: n soft resets of the VM, heaps printed
//   moy_kernel.lit()               ms after the app's start the kernel lit the logo, or None
//   moy_kernel.app()               ms after a power-on app_main began (RTC clock), or None
//   moy_kernel.start()             'boot', or 'return' after a VM stop
//   moy_kernel.stop()              the loop ends at this frame and the VM stops
//                                  for the run the Player launched
//   moy_kernel.resume([text])      the resume record: set it, or read it (None)
//   moy_kernel.stamp(part)         the console's part of the start: 2 IMPORTS,
//                                  3 WS, 4 WIRED (moy_kernel.h's MOY_STAMP_*)
//   moy_kernel.stamps()            the start's six stamps, ms after the app's start
//                                  (None: not reached): exit, vm, imports, ws,
//                                  wired, frame
//   moy_kernel.kpool()             (high-water bytes, misses, bytes) of the
//                                  kernel's small-block pool, THE REGION
//                                  (moy_kmem.h), None on a board that keeps none
//   moy_kernel.kmem_mark()         THE MARK (moy_kmem.h): a board's start ends
//                                  here (the consoles' first frame marks it)
//   moy_kernel.kalloc_late()       (lost, [(ra, bytes, life), ...]): the RUN,
//                                  BRIEF and BOARD blocks made after the mark
//                                  that are alive (life moy_life_t's number),
//                                  None before it
//   moy_kernel.gc_islands(min_free=4096)   THE GC WALK (below; an address
//                                  is `at`, its sixteenth): each gc
//                                  area (at, bytes, largest free run, the
//                                  blocks below and above that run) and
//                                  the live runs with min_free free bytes on
//                                  both sides, (area, at, bytes, below, above)
//   moy_kernel.gc_objs(at, bytes)  the blocks starting in that range: (at,
//                                  bytes, type name or None)
//   moy_kernel.gc_refs(at, most=8) the live blocks pointing into the block at
//                                  `at`, as gc_objs names them (at 0: a VM root)
//   moy_kernel.tasks()             ((name, stack bytes, internal bytes, in a
//                                  heap, stack never used), ...): every
//                                  FreeRTOS task, the internal SRAM its stack
//                                  and control block hold, whether its stack
//                                  is a heap block (a static one is not), and
//                                  its stack's high-water margin in bytes
//   moy_kernel.bands()             bytes of internal SRAM the panel flush's
//                                  bounce slots hold (native/moy_flush), None
//                                  on a board that does not link it
//   moy_kernel.sram_watch(on)      True: internal SRAM's low-water restarts
//                                  now; False: the least free since (bytes)
//                                  and the low-water is since boot again
//   moy_kernel.stack_watch(on)     True: the VM task's stack low-water
//                                  restarts now; False: the least of it left
//                                  free since (bytes)
//   moy_kernel.time_imports(rows)  DEV: the memory census's import timer
//                                  (device/mem_census.py), installed as
//                                  builtins.__import__ by the census
//
//   moy_crash.arm(role, id)        the ledger's OPEN id (None clears), into RTC
//   moy_crash.last()               the last record this board made, or None
//   moy_crash.take()               this boot's fresh record, once, or None
//   moy_crash.crash_limit([n])     (limit, crashes): the console's crashes in a
//                                  row that open the recovery console, set first
//   moy_crash.dump()               the core dump's size in flash, or None
//   moy_crash.clear_dump()         erase it: True once it is gone
//   moy_crash.panic(how[, us])     DEV: 'fault' (a store to 0) or 'abort', now or
//                                  `us` from now while the caller goes on

#include <string.h>

#include "py/gc.h"
#include "py/runtime.h"
#include "py/objstr.h"
#include "py/builtin.h"
#include "py/mphal.h"
#include "py/mpthread.h"

#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "esp_private/freertos_debug.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"

#include "moy_boot.h"
#include "moy_screen.h"
#include "moy_boot_anim.h"
#include "moy_crash.h"
#include "moy_kernel.h"
#include "moy_kmem.h"

// ---- moy_kernel ---------------------------------------------------------------

static mp_obj_t mod_boot_ok(void) {
    moy_kernel_boot_ok();
    if (moy_kernel_kstop_next()) {
        mp_raise_type(&mp_type_SystemExit);     // kstop: the next reset
    }
    return mp_const_none;
}

// kstop(n): leave the console now, and again each time it proves itself,
// until n soft resets have run.
static mp_obj_t mod_kstop(mp_obj_t n) {
    moy_kernel_kstop(mp_obj_get_int(n));
    mp_raise_type(&mp_type_SystemExit);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_kstop_obj, mod_kstop);

static mp_obj_t mod_lit(void) {
    uint32_t ms = moy_kernel_lit_ms();
    return ms ? mp_obj_new_int_from_uint(ms) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_lit_obj, mod_lit);

static mp_obj_t mod_app(void) {
    uint32_t ms = moy_kernel_app_ms();
    return ms ? mp_obj_new_int_from_uint(ms) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_app_obj, mod_app);
static MP_DEFINE_CONST_FUN_OBJ_0(mod_boot_ok_obj, mod_boot_ok);

// splash() -> the splash's palette as bytes (moy_scr.h's words, native
// order), the one first light drew with; None on a board with no panel.
// splash(b) keeps `b` for the next boot's first light: whether it wrote.
static mp_obj_t mod_splash(size_t n_args, const mp_obj_t *args) {
    #if !MOY_KERNEL_SCR
    (void)args;
    return n_args == 0 ? mp_const_none : mp_const_false;
    #else
    uint16_t pal[MOY_SPLASH_PAL];
    if (n_args == 0) {
        if (moy_kernel_splash_pal(pal) < 0) {
            return mp_const_none;
        }
        return mp_obj_new_bytes((const byte *)pal, sizeof(pal));
    }
    mp_buffer_info_t b;
    mp_get_buffer_raise(args[0], &b, MP_BUFFER_READ);
    if (b.len != sizeof(pal)) {
        mp_raise_ValueError(MP_ERROR_TEXT("splash palette"));
    }
    memcpy(pal, b.buf, sizeof(pal));
    return mp_obj_new_bool(moy_kernel_splash_keep(pal));
    #endif
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_splash_obj, 0, 1, mod_splash);

static mp_obj_t mod_start(void) {
    return MP_OBJ_NEW_QSTR(moy_kernel_start() == MOY_START_RETURN ? MP_QSTR_return
                                                                 : MP_QSTR_boot);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_start_obj, mod_start);

static mp_obj_t mod_stop(void) {
    moy_kernel_stop(MOY_STOP_RUN);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_stop_obj, mod_stop);

static mp_obj_t mod_resume(size_t n_args, const mp_obj_t *args) {
    if (n_args > 0) {
        size_t n;
        const char *t = mp_obj_str_get_data(args[0], &n);
        moy_kernel_resume_set(t, n);
        return mp_const_none;
    }
    const char *t;
    size_t n = moy_kernel_resume(&t);
    return t == NULL ? mp_const_none : mp_obj_new_str(t, n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_resume_obj, 0, 1, mod_resume);

static mp_obj_t mod_stamp(mp_obj_t part) {
    int k = mp_obj_get_int(part);
    if (k > MOY_STAMP_VM && k < MOY_STAMP_FRAME) {
        moy_kernel_stamp(k);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_stamp_obj, mod_stamp);

static mp_obj_t mod_stamps(void) {
    const uint32_t *s = moy_kernel_stamps();
    mp_obj_t t[MOY_STAMPS];
    for (int k = 0; k < MOY_STAMPS; k++) {
        t[k] = s[k] || k == MOY_STAMP_EXIT ? mp_obj_new_int_from_uint(s[k]) : mp_const_none;
    }
    return mp_obj_new_tuple(MOY_STAMPS, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_stamps_obj, mod_stamps);

// The four notes' figures as a tuple, a note's None where no chime was heard.
static mp_obj_t beats_tuple(const int16_t *ms) {
    mp_obj_t t[4];
    for (int i = 0; i < 4; i++) {
        t[i] = ms[i] == MOY_BOOT_SYNC_NONE ? mp_const_none : MP_OBJ_NEW_SMALL_INT(ms[i]);
    }
    return mp_obj_new_tuple(4, t);
}

// boot_play() -> (frames, dropped, played_ms, gap_ms_max, draw_us_max, owed,
// chime, lit_ms, done, fps x 10, draw_us_avg, beats, beats_own, fails,
// gap_at_ms), the boot
// animation's figures (moy_boot.h), or None where none played this boot.
static mp_obj_t mod_boot_play(void) {
    moy_boot_play_stats_t st;
    if (!moy_boot_play_stats(&st)) {
        return mp_const_none;
    }
    mp_obj_t t[15] = {
        mp_obj_new_int_from_uint(st.frames), mp_obj_new_int_from_uint(st.dropped),
        mp_obj_new_int_from_uint(st.played_ms), mp_obj_new_int_from_uint(st.gap_ms_max),
        mp_obj_new_int_from_uint(st.draw_us_max), mp_obj_new_int_from_uint(st.owed),
        mp_obj_new_int(st.chime), mp_obj_new_int_from_uint(st.lit_ms), mp_obj_new_bool(st.done),
        mp_obj_new_int_from_uint(st.frames * 10000u / MOY_BOOT_ANIM_STILL_MS),
        mp_obj_new_int_from_uint(st.frames ? st.draw_us_sum / st.frames : 0u),
        beats_tuple(st.beat_ms), beats_tuple(st.beat_own_ms),
        mp_obj_new_int_from_uint(st.fails), mp_obj_new_int_from_uint(st.gap_at_ms),
    };
    return mp_obj_new_tuple(15, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_boot_play_obj, mod_boot_play);

// boot_held() -> whether the console's boot screen waits for the boot
// animation now: while it plays (moy_boot.h), which hides it.
static mp_obj_t mod_boot_held(void) {
    moy_boot_play_stats_t st;
    return mp_obj_new_bool(moy_boot_play_stats(&st) && !st.done);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_boot_held_obj, mod_boot_held);

#if MOY_KERNEL_BOOT_PLAY
// boot_anim() -> whether the next START boot plays the boot animation;
// boot_anim(on) keeps that for it (moy_boot.h): whether it wrote. Absent on
// an image without one, which is how Settings knows to offer no row.
static mp_obj_t mod_boot_anim(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        return mp_obj_new_bool(moy_kernel_boot_anim_kept());
    }
    return mp_obj_new_bool(moy_kernel_boot_anim_keep(mp_obj_is_true(args[0])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_boot_anim_obj, 0, 1, mod_boot_anim);
#endif

// card() -> whether a start mounts the card in the slot; card(on) keeps
// that for the next start (moy_boot.h): whether it wrote.
static mp_obj_t mod_card(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        return mp_obj_new_bool(moy_kernel_card_kept());
    }
    return mp_obj_new_bool(moy_kernel_card_keep(mp_obj_is_true(args[0])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_card_obj, 0, 1, mod_card);

#ifdef MOY_KERNEL_PANEL
// screen() -> the orientation the next start's screen takes, "portrait" or
// "landscape", or None on a board with one (its board.toml's [panel]
// orientations); screen(name) keeps it for the next start (moy_screen.h):
// whether it wrote. This start's is the console's size.
static mp_obj_t mod_screen(size_t n_args, const mp_obj_t *args) {
    const bool own_portrait = MOY_KERNEL_PANEL_H > MOY_KERNEL_PANEL_W;
    int kept = moy_kernel_turn_kept();
    if (kept < 0) {
        return mp_const_none;
    }
    if (n_args == 0) {
        bool portrait = own_portrait != (kept == 1);
        return MP_OBJ_NEW_QSTR(portrait ? MP_QSTR_portrait : MP_QSTR_landscape);
    }
    qstr q = mp_obj_str_get_qstr(args[0]);
    if (q != MP_QSTR_portrait && q != MP_QSTR_landscape) {
        mp_raise_ValueError(MP_ERROR_TEXT("portrait or landscape"));
    }
    return mp_obj_new_bool(moy_kernel_turn_keep((q == MP_QSTR_portrait) != own_portrait));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_screen_obj, 0, 1, mod_screen);
#endif

// boot_play_wait() -> None once the glass is the console's (moy_boot.h).
static mp_obj_t mod_boot_play_wait(void) {
    moy_boot_play_stats_t st;
    if (moy_boot_play_stats(&st) && !st.done) {
        MP_THREAD_GIL_EXIT();
        moy_boot_play_wait();
        MP_THREAD_GIL_ENTER();
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_boot_play_wait_obj, mod_boot_play_wait);

static mp_obj_t mod_boot_failed(mp_obj_t what) {
    moy_kernel_boot_failed(mp_obj_str_get_str(what));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_boot_failed_obj, mod_boot_failed);

static mp_obj_t mod_mode(void) {
    switch (moy_kernel_mode()) {
        case MOY_BOOT_SAFE: return MP_OBJ_NEW_QSTR(MP_QSTR_safe);
        case MOY_BOOT_REPL: return MP_OBJ_NEW_QSTR(MP_QSTR_repl);
        default: return MP_OBJ_NEW_QSTR(MP_QSTR_start);
    }
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_mode_obj, mod_mode);

static mp_obj_t mod_test(mp_obj_t kind) {
    const char *k = mp_obj_str_get_str(kind);
    if (strcmp(k, "vm_start") == 0) {
        moy_kernel_test_restart(MOY_TEST_VM_START);
    } else if (strcmp(k, "heap") == 0) {
        moy_kernel_test_restart(MOY_TEST_HEAP);
    }
    mp_raise_ValueError(MP_ERROR_TEXT("test: 'vm_start' or 'heap'"));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_test_obj, mod_test);

static mp_obj_t mod_build(void) {
    return mp_obj_new_int_from_uint(moy_kernel_build());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_build_obj, mod_build);

static mp_obj_t mod_feed(void) {
    moy_kernel_feed();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_feed_obj, mod_feed);

static mp_obj_t mod_rest(void) {
    moy_kernel_rest();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_rest_obj, mod_rest);

static mp_obj_t mod_watchdog(size_t n_args, const mp_obj_t *args) {
    uint32_t timeout_ms, max_gap_ms, frames;
    bool armed = moy_kernel_watchdog(&timeout_ms, &max_gap_ms, &frames,
                                     n_args > 0 && mp_obj_is_true(args[0]));
    mp_obj_t t[4] = {
        mp_obj_new_bool(armed),
        mp_obj_new_int_from_uint(timeout_ms),
        mp_obj_new_int_from_uint(max_gap_ms),
        mp_obj_new_int_from_uint(frames),
    };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_watchdog_obj, 0, 1, mod_watchdog);

// THE CENSUS'S IMPORT TIMER. Every module's first import, timed inclusive of
// what it imports, as (name, depth, us) rows appended to the census's list
// when it finishes. It is C so that each import level it wraps costs this
// frame and nothing more: a Python hook added a bytecode frame per level, and
// an armed start's imports, eight deep, left 88 bytes of the VM task's stack
// (#224). A name already in sys.modules, or timed once (a built-in module
// never enters sys.modules), goes straight through. The rows and the seen
// names are one root pointer, so a VM stop's root sweep drops them with the
// VM; the census installs the timer again at the next start.
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_kernel_imports);
static int s_import_depth;

static void import_row(mp_obj_t rows, mp_obj_t name, int depth, uint32_t t0) {
    mp_obj_t t[3] = {
        name, MP_OBJ_NEW_SMALL_INT(depth),
        mp_obj_new_int_from_uint(mp_hal_ticks_us() - t0),
    };
    mp_obj_list_append(rows, mp_obj_new_tuple(3, t));
}

static mp_obj_t mod_timed_import(size_t n_args, const mp_obj_t *args) {
    mp_obj_t st = MP_STATE_VM(moy_kernel_imports);
    if (st == MP_OBJ_NULL || st == mp_const_none) {
        return mp_builtin___import__(n_args, args);
    }
    mp_obj_t *it;
    mp_obj_get_array_fixed_n(st, 2, &it);
    mp_map_t *seen = mp_obj_dict_get_map(it[1]);
    if (mp_map_lookup(&MP_STATE_VM(mp_loaded_modules_dict).map, args[0], MP_MAP_LOOKUP) != NULL
        || mp_map_lookup(seen, args[0], MP_MAP_LOOKUP) != NULL) {
        return mp_builtin___import__(n_args, args);
    }
    mp_obj_dict_store(it[1], args[0], mp_const_true);
    int depth = s_import_depth++;
    uint32_t t0 = mp_hal_ticks_us();
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t m = mp_builtin___import__(n_args, args);
        nlr_pop();
        s_import_depth = depth;
        import_row(it[0], args[0], depth, t0);
        return m;
    }
    s_import_depth = depth;
    import_row(it[0], args[0], depth, t0);
    nlr_jump(nlr.ret_val);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_timed_import_obj, 1, 5, mod_timed_import);

// time_imports(rows) -> the timer to install as builtins.__import__; `rows`
// the list it appends to.
static mp_obj_t mod_time_imports(mp_obj_t rows) {
    mp_obj_t t[2] = { rows, mp_obj_new_dict(0) };
    MP_STATE_VM(moy_kernel_imports) = mp_obj_new_tuple(2, t);
    s_import_depth = 0;
    return MP_OBJ_FROM_PTR(&mod_timed_import_obj);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_time_imports_obj, mod_time_imports);

static mp_obj_t mod_kpool(void) {
    size_t size, high;
    uint32_t misses;
    if (!moy_kpool_stats(&size, &high, &misses)) {
        return mp_const_none;
    }
    mp_obj_t t[3] = { mp_obj_new_int_from_uint(high), mp_obj_new_int_from_uint(misses),
                      mp_obj_new_int_from_uint(size) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kpool_obj, mod_kpool);

// landing() -> the bytes of the hole cut at the internal heap's free run's
// foot, or 0 (moy_kmem.h, THE LANDING).
static mp_obj_t mod_landing(void) {
    return mp_obj_new_int_from_uint(moy_kmem_landing());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_landing_obj, mod_landing);

// svc_pool() -> (high, misses), or None: the Lua services' pool
// (native/moycore/moycore_svc.h, THE POOL), its bytes in use at the high
// water and the blocks it could not take.
bool moycore_svc_pool_stats(size_t *high, uint32_t *misses);
#pragma weak moycore_svc_pool_stats
static mp_obj_t mod_svc_pool(void) {
    size_t high;
    uint32_t misses;
    if (moycore_svc_pool_stats == NULL || !moycore_svc_pool_stats(&high, &misses)) {
        return mp_const_none;
    }
    mp_obj_t t[2] = { mp_obj_new_int_from_uint(high), mp_obj_new_int_from_uint(misses) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_svc_pool_obj, mod_svc_pool);

// The tasks a read names at most; a board runs about thirty.
#define TASKS_MAX 64

typedef struct {
    char name[configMAX_TASK_NAME_LEN];
    uint8_t *stack;
    uint32_t bytes;
    uint32_t internal;
    uint32_t unused;
} task_row_t;

// The snapshot is taken with this core's scheduler suspended and copied out
// before anything allocates; a task the other core deletes in that window
// is the one race left, and a meter read at an idle desk does not meet it.
// Whether a stack is a heap block is asked after the resume: the check
// takes the heap's lock.
static mp_obj_t mod_tasks(void) {
    TaskSnapshot_t *snap = m_new(TaskSnapshot_t, TASKS_MAX);
    task_row_t *rows = m_new(task_row_t, TASKS_MAX);
    UBaseType_t tcb = 0;
    vTaskSuspendAll();
    UBaseType_t n = uxTaskGetSnapshotAll(snap, TASKS_MAX, &tcb);
    for (UBaseType_t i = 0; i < n; i++) {
        TaskHandle_t h = (TaskHandle_t)snap[i].pxTCB;
        uint8_t *lo = pxTaskGetStackStart(h);
        uint8_t *hi = (uint8_t *)snap[i].pxEndOfStack;
        uint32_t bytes = (lo != NULL && hi > lo) ? (uint32_t)(hi - lo) + sizeof(StackType_t) : 0;
        task_row_t *r = &rows[i];
        strncpy(r->name, pcTaskGetName(h), sizeof(r->name) - 1);
        r->name[sizeof(r->name) - 1] = 0;
        r->stack = lo;
        r->bytes = bytes;
        r->internal = (esp_ptr_internal(lo) ? bytes : 0)
                      + (esp_ptr_internal(snap[i].pxTCB) ? (uint32_t)tcb : 0);
        r->unused = (uint32_t)uxTaskGetStackHighWaterMark(h) * sizeof(StackType_t);
    }
    xTaskResumeAll();
    mp_obj_t out = mp_obj_new_tuple(n, NULL);
    for (UBaseType_t i = 0; i < n; i++) {
        task_row_t *r = &rows[i];
        bool heap = r->stack != NULL && heap_caps_check_integrity_addr((intptr_t)r->stack, false);
        mp_obj_t t[5] = {
            mp_obj_new_str(r->name, strlen(r->name)),
            mp_obj_new_int_from_uint(r->bytes),
            mp_obj_new_int_from_uint(r->internal),
            mp_obj_new_bool(heap),
            mp_obj_new_int_from_uint(r->unused),
        };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(out))->items[i] = mp_obj_new_tuple(5, t);
    }
    m_del(TaskSnapshot_t, snap, TASKS_MAX);
    m_del(task_row_t, rows, TASKS_MAX);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_tasks_obj, mod_tasks);

// IDF's local low-water: between a start and its stop the heaps' minimum
// free counts from the start, so a check reads the least internal SRAM its
// own window left, not the boot's.
static mp_obj_t mod_sram_watch(mp_obj_t on) {
    if (mp_obj_is_true(on)) {
        return mp_obj_new_bool(heap_caps_monitor_local_minimum_free_size_start() == ESP_OK);
    }
    size_t low = heap_caps_get_minimum_free_size(MOY_KMEM_SRAM_CAPS);
    if (heap_caps_monitor_local_minimum_free_size_stop() != ESP_OK) {
        return mp_const_none;
    }
    return mp_obj_new_int_from_uint(low);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_sram_watch_obj, mod_sram_watch);

// The VM task's stack low-water from now: its free part is filled again
// with the pattern FreeRTOS's high-water mark counts (tskSTACK_FILL_BYTE),
// from the stack's end to STACK_GAP under the caller, which an interrupt's
// frame may take meanwhile; the mark then counts from this call, not from
// the boot.
#define STACK_GAP 1024
static mp_obj_t mod_stack_watch(mp_obj_t on) {
    if (mp_obj_is_true(on)) {
        volatile uint32_t here = 0;
        uint32_t *lo = (uint32_t *)pxTaskGetStackStart(NULL);
        uint32_t *hi = (uint32_t *)(((uintptr_t)&here - STACK_GAP) & ~(uintptr_t)3);
        for (uint32_t *p = lo; p < hi; p++) {
            *p = 0xa5a5a5a5u;
        }
        return mp_const_true;
    }
    return mp_obj_new_int_from_uint(uxTaskGetStackHighWaterMark(NULL) * sizeof(StackType_t));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_stack_watch_obj, mod_stack_watch);

// Weak: a board without the panel flush (a P4's compositor, a headless
// board) does not link it.
#if __has_include("moy_flush.h")
#include "moy_flush.h"
#else
size_t moy_flush_sram(void);
#endif
#pragma weak moy_flush_sram

static mp_obj_t mod_bands(void) {
    if (moy_flush_sram == NULL) {
        return mp_const_none;
    }
    return mp_obj_new_int_from_uint(moy_flush_sram());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_bands_obj, mod_bands);

// kalloc_sites(psram=False) -> [(ra, bytes, blocks)], the internal SRAM
// moy_kalloc's blocks hold now (`psram` True or 1: every PSRAM block the
// ledger booked; 2: those outside the region) by the code that asked
// (moy_kmem.h, moy_kmem_sites), or None on a board that keeps no table.
#include "moy_kmem.h"
#define KALLOC_ROWS 48
static mp_obj_t mod_kalloc_sites(size_t n_args, const mp_obj_t *args) {
    moy_kmem_site_t rows[KALLOC_ROWS];
    int psram = n_args == 0 ? 0 : mp_obj_is_int(args[0]) ? (int)mp_obj_get_int(args[0])
                                : mp_obj_is_true(args[0]);
    int n = moy_kmem_sites(rows, KALLOC_ROWS, psram);
    if (n < 0) {
        return mp_const_none;
    }
    mp_obj_t l = mp_obj_new_list(0, NULL);
    for (int i = 0; i < n; i++) {
        mp_obj_t t[3] = { mp_obj_new_int_from_uint(rows[i].ra),
                          mp_obj_new_int_from_uint(rows[i].bytes),
                          mp_obj_new_int_from_uint(rows[i].blocks) };
        mp_obj_list_append(l, mp_obj_new_tuple(3, t));
    }
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_kalloc_sites_obj, 0, 1, mod_kalloc_sites);

static mp_obj_t mod_kmem_mark(void) {
    moy_kmem_mark();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kmem_mark_obj, mod_kmem_mark);

static mp_obj_t mod_kalloc_late(void) {
    moy_kmem_late_row_t rows[KALLOC_ROWS];
    uint32_t lost;
    int n = moy_kmem_late(rows, KALLOC_ROWS, &lost);
    if (n < 0) {
        return mp_const_none;
    }
    mp_obj_t l = mp_obj_new_list(0, NULL);
    for (int i = 0; i < n && i < KALLOC_ROWS; i++) {
        mp_obj_t t[3] = { mp_obj_new_int_from_uint(rows[i].ra),
                          mp_obj_new_int_from_uint(rows[i].bytes),
                          mp_obj_new_int_from_uint(rows[i].life) };
        mp_obj_list_append(l, mp_obj_new_tuple(3, t));
    }
    mp_obj_t t[2] = { mp_obj_new_int_from_uint(lost), l };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kalloc_late_obj, mod_kalloc_late);

// THE GC WALK (tools/board.py BOARD gcwalk): the gc heap read block by block,
// a diagnosis on the bench that nothing on the console calls. Each read
// collects first, so what it reads is what lives, and keeps what it finds on
// its own stack until the walk is done, so its answer's objects are never
// part of what it read. A block's kind is the allocation table's (py/gc.c's
// ATB): 0 free, 1 a head, 2 a tail. An address crosses as its sixteenth
// (`at` below), a small int: a big int would hold the address itself in its
// digits, which the walk would then find as one more holder.
#define GW_BLOCK ((size_t)MICROPY_BYTES_PER_GC_BLOCK)
#define GW_MAX 48
#define GW_AREAS 24

static unsigned gw_kind(const mp_state_mem_area_t *a, size_t b) {
    return (a->gc_alloc_table_start[b / 4u] >> (2u * (b & 3u))) & 3u;
}

static size_t gw_count(const mp_state_mem_area_t *a) {
    return (size_t)(a->gc_pool_end - a->gc_pool_start) / GW_BLOCK;
}

static const mp_state_mem_area_t *gw_next(const mp_state_mem_area_t *a) {
    #if MICROPY_GC_SPLIT_HEAP
    return a->next;
    #else
    (void)a;
    return NULL;
    #endif
}

static size_t gw_len(const mp_state_mem_area_t *a, size_t b) {
    size_t n = gw_count(a), e = b + 1u;
    while (e < n && gw_kind(a, e) == 2u) {
        e++;
    }
    return e - b;
}

// The type a block's first word names, where it names one: the block is an
// object's. A type is the image's read-only data, or RAM a load may read (a
// class the heap holds among it); any other word is no type, and is never
// read through.
extern int _rodata_start, _rodata_end;

static qstr gw_type(const void *p) {
    const mp_obj_type_t *t = *(const mp_obj_type_t *const *)p;
    bool rodata = (uintptr_t)t >= (uintptr_t)&_rodata_start
                  && (uintptr_t)t < (uintptr_t)&_rodata_end;
    if (((uintptr_t)t & 3u) != 0u || !(rodata || esp_ptr_byte_accessible(t))) {
        return MP_QSTRnull;
    }
    return t->base.type == &mp_type_type ? (qstr)t->name : MP_QSTRnull;
}

static mp_obj_t gw_name(qstr q) {
    return q == MP_QSTRnull ? mp_const_none : MP_OBJ_NEW_QSTR(q);
}

// The head block holding `p` and its area, or NULL where `p` is not in the
// heap or lies in a free block.
static const mp_state_mem_area_t *gw_find(uintptr_t p, size_t *head) {
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL; a = gw_next(a)) {
        if (p >= (uintptr_t)a->gc_pool_start && p < (uintptr_t)a->gc_pool_end) {
            size_t b = (p - (uintptr_t)a->gc_pool_start) / GW_BLOCK;
            while (b > 0u && gw_kind(a, b) == 2u) {
                b--;
            }
            if (gw_kind(a, b) != 1u) {
                return NULL;
            }
            *head = b;
            return a;
        }
    }
    return NULL;
}

typedef struct {
    uintptr_t at;
    uint32_t bytes, below, above, area;
} gw_island_t;

// gc_islands(min_free) -> (((at, bytes, largest free, the block below it,
// the block above it), ...),
// ((area, at, bytes, free below, free above), ...)): each area, and the runs
// of live blocks with at least `min_free` free bytes on both sides, the
// GW_MAX that split the most free bytes.
static mp_obj_t mod_gc_islands(size_t n_args, const mp_obj_t *args) {
    size_t min_free = n_args > 0 ? (size_t)mp_obj_get_int(args[0]) : 4096u;
    gc_collect();
    gw_island_t keep[GW_MAX];
    uint32_t areas[GW_AREAS][5];
    int kept = 0, na = 0;
    uint32_t ai = 0;
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL; a = gw_next(a), ai++) {
        size_t n = gw_count(a), b = 0, below = 0, largest = 0, lo = 0, hi = 0;
        while (b < n) {
            size_t s = b;
            if (gw_kind(a, b) == 0u) {
                while (b < n && gw_kind(a, b) == 0u) {
                    b++;
                }
                below = (b - s) * GW_BLOCK;
                if (below > largest) {
                    largest = below;
                    lo = s;
                    hi = b;
                }
                continue;
            }
            while (b < n && gw_kind(a, b) != 0u) {
                b++;
            }
            size_t e = b;
            while (e < n && gw_kind(a, e) == 0u) {
                e++;
            }
            size_t above = (e - b) * GW_BLOCK;
            if (below >= min_free && above >= min_free) {
                gw_island_t it = { (uintptr_t)(a->gc_pool_start + s * GW_BLOCK),
                                   (uint32_t)((b - s) * GW_BLOCK), (uint32_t)below,
                                   (uint32_t)above, ai };
                int at = kept;
                if (kept == GW_MAX) {
                    at = 0;
                    for (int i = 1; i < kept; i++) {
                        if (keep[i].below + keep[i].above < keep[at].below + keep[at].above) {
                            at = i;
                        }
                    }
                    if (keep[at].below + keep[at].above >= it.below + it.above) {
                        at = -1;
                    }
                } else {
                    kept++;
                }
                if (at >= 0) {
                    keep[at] = it;
                }
            }
            below = 0;
        }
        if (na < GW_AREAS) {
            areas[na][0] = (uint32_t)(uintptr_t)a->gc_pool_start;
            areas[na][1] = (uint32_t)(n * GW_BLOCK);
            areas[na][2] = (uint32_t)largest;
            // the blocks either side of the largest free run (0: none)
            size_t h = lo;
            while (h > 0u && gw_kind(a, h - 1u) == 2u) {
                h--;
            }
            areas[na][3] = lo > 0u ? (uint32_t)(uintptr_t)(a->gc_pool_start + (h - 1u) * GW_BLOCK) : 0u;
            areas[na][4] = hi < n ? (uint32_t)(uintptr_t)(a->gc_pool_start + hi * GW_BLOCK) : 0u;
            na++;
        }
    }
    mp_obj_t al = mp_obj_new_tuple(na, NULL);
    for (int i = 0; i < na; i++) {
        mp_obj_t t[5] = { MP_OBJ_NEW_SMALL_INT(areas[i][0] >> 4),
                          mp_obj_new_int_from_uint(areas[i][1]),
                          mp_obj_new_int_from_uint(areas[i][2]),
                          MP_OBJ_NEW_SMALL_INT(areas[i][3] >> 4),
                          MP_OBJ_NEW_SMALL_INT(areas[i][4] >> 4) };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(al))->items[i] = mp_obj_new_tuple(5, t);
    }
    mp_obj_t il = mp_obj_new_tuple(kept, NULL);
    for (int i = 0; i < kept; i++) {
        mp_obj_t t[5] = { mp_obj_new_int_from_uint(keep[i].area),
                          MP_OBJ_NEW_SMALL_INT(keep[i].at >> 4),
                          mp_obj_new_int_from_uint(keep[i].bytes),
                          mp_obj_new_int_from_uint(keep[i].below),
                          mp_obj_new_int_from_uint(keep[i].above) };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(il))->items[i] = mp_obj_new_tuple(5, t);
    }
    mp_obj_t r[2] = { al, il };
    return mp_obj_new_tuple(2, r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_gc_islands_obj, 0, 1, mod_gc_islands);

typedef struct {
    uintptr_t at;
    uint32_t bytes;
    qstr type;
} gw_block_t;

static mp_obj_t gw_blocks(const gw_block_t *k, int n) {
    mp_obj_t l = mp_obj_new_tuple(n, NULL);
    for (int i = 0; i < n; i++) {
        mp_obj_t t[3] = { MP_OBJ_NEW_SMALL_INT(k[i].at >> 4),
                          mp_obj_new_int_from_uint(k[i].bytes), gw_name(k[i].type) };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(l))->items[i] = mp_obj_new_tuple(3, t);
    }
    return l;
}

// gc_objs(at, bytes) -> ((at, bytes, type name or None), ...): the blocks
// that start in [at, at + bytes), the first GW_MAX.
static mp_obj_t mod_gc_objs(mp_obj_t at_in, mp_obj_t bytes_in) {
    uintptr_t lo = (uintptr_t)mp_obj_get_int(at_in) << 4;
    uintptr_t hi = lo + (uintptr_t)mp_obj_get_int(bytes_in);
    gc_collect();
    gw_block_t k[GW_MAX];
    int n = 0;
    size_t head;
    const mp_state_mem_area_t *a = gw_find(lo, &head);
    if (a != NULL) {
        size_t cnt = gw_count(a);
        for (size_t b = head; b < cnt && n < GW_MAX; b++) {
            uintptr_t p = (uintptr_t)(a->gc_pool_start + b * GW_BLOCK);
            if (p >= hi) {
                break;
            }
            if (gw_kind(a, b) == 1u) {
                k[n++] = (gw_block_t){ p, (uint32_t)(gw_len(a, b) * GW_BLOCK), gw_type((void *)p) };
            }
        }
    }
    return gw_blocks(k, n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_gc_objs_obj, mod_gc_objs);

// gc_refs(at, most=8) -> ((at, bytes, type name or None), ...): the live
// blocks holding a word that points into the block at `at`, `at` 0 for the
// VM's roots (mp_state_ctx's, as the collector scans them); None where `at`
// is in no live block.
static mp_obj_t mod_gc_refs(size_t n_args, const mp_obj_t *args) {
    uintptr_t p = (uintptr_t)mp_obj_get_int(args[0]) << 4;
    int most = n_args > 1 ? mp_obj_get_int(args[1]) : 8;
    most = most < 1 ? 1 : most > GW_MAX ? GW_MAX : most;
    gc_collect();
    size_t head;
    const mp_state_mem_area_t *ta = gw_find(p, &head);
    if (ta == NULL) {
        return mp_const_none;
    }
    uintptr_t lo = (uintptr_t)(ta->gc_pool_start + head * GW_BLOCK);
    uintptr_t hi = lo + gw_len(ta, head) * GW_BLOCK;
    gw_block_t k[GW_MAX];
    int n = 0;
    void **roots = (void **)((uint8_t *)&mp_state_ctx + offsetof(mp_state_ctx_t, thread.dict_locals));
    void **rend = (void **)((uint8_t *)&mp_state_ctx + offsetof(mp_state_ctx_t, vm.qstr_last_chunk));
    for (void **w = roots; w < rend; w++) {
        if ((uintptr_t)*w >= lo && (uintptr_t)*w < hi) {
            k[n++] = (gw_block_t){ 0u, 0u, MP_QSTRnull };
            break;
        }
    }
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL && n < most; a = gw_next(a)) {
        size_t cnt = gw_count(a);
        for (size_t b = 0; b < cnt && n < most; b++) {
            if (gw_kind(a, b) != 1u) {
                continue;
            }
            size_t len = gw_len(a, b);
            uintptr_t *w = (uintptr_t *)(a->gc_pool_start + b * GW_BLOCK);
            uintptr_t *we = w + len * GW_BLOCK / sizeof(uintptr_t);
            if ((uintptr_t)w != lo) {
                for (; w < we; w++) {
                    if (*w >= lo && *w < hi) {
                        uintptr_t at = (uintptr_t)(a->gc_pool_start + b * GW_BLOCK);
                        k[n++] = (gw_block_t){ at, (uint32_t)(len * GW_BLOCK), gw_type((void *)at) };
                        break;
                    }
                }
            }
            b += len - 1u;
        }
    }
    return gw_blocks(k, n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_gc_refs_obj, 1, 2, mod_gc_refs);

static const mp_rom_map_elem_t moy_kernel_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_kalloc_sites), MP_ROM_PTR(&mod_kalloc_sites_obj) },
    { MP_ROM_QSTR(MP_QSTR_kalloc_late), MP_ROM_PTR(&mod_kalloc_late_obj) },
    { MP_ROM_QSTR(MP_QSTR_kmem_mark), MP_ROM_PTR(&mod_kmem_mark_obj) },
    { MP_ROM_QSTR(MP_QSTR_gc_islands), MP_ROM_PTR(&mod_gc_islands_obj) },
    { MP_ROM_QSTR(MP_QSTR_gc_objs), MP_ROM_PTR(&mod_gc_objs_obj) },
    { MP_ROM_QSTR(MP_QSTR_gc_refs), MP_ROM_PTR(&mod_gc_refs_obj) },
    { MP_ROM_QSTR(MP_QSTR_bands), MP_ROM_PTR(&mod_bands_obj) },
    { MP_ROM_QSTR(MP_QSTR_tasks), MP_ROM_PTR(&mod_tasks_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram_watch), MP_ROM_PTR(&mod_sram_watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_stack_watch), MP_ROM_PTR(&mod_stack_watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_kpool), MP_ROM_PTR(&mod_kpool_obj) },
    { MP_ROM_QSTR(MP_QSTR_landing), MP_ROM_PTR(&mod_landing_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_pool), MP_ROM_PTR(&mod_svc_pool_obj) },
    { MP_ROM_QSTR(MP_QSTR_time_imports), MP_ROM_PTR(&mod_time_imports_obj) },
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_kernel) },
    { MP_ROM_QSTR(MP_QSTR_boot_ok), MP_ROM_PTR(&mod_boot_ok_obj) },
    { MP_ROM_QSTR(MP_QSTR_kstop), MP_ROM_PTR(&mod_kstop_obj) },
    { MP_ROM_QSTR(MP_QSTR_lit), MP_ROM_PTR(&mod_lit_obj) },
    { MP_ROM_QSTR(MP_QSTR_app), MP_ROM_PTR(&mod_app_obj) },
    { MP_ROM_QSTR(MP_QSTR_splash), MP_ROM_PTR(&mod_splash_obj) },
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&mod_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&mod_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_resume), MP_ROM_PTR(&mod_resume_obj) },
    { MP_ROM_QSTR(MP_QSTR_stamp), MP_ROM_PTR(&mod_stamp_obj) },
    { MP_ROM_QSTR(MP_QSTR_stamps), MP_ROM_PTR(&mod_stamps_obj) },
    { MP_ROM_QSTR(MP_QSTR_boot_failed), MP_ROM_PTR(&mod_boot_failed_obj) },
    { MP_ROM_QSTR(MP_QSTR_boot_play), MP_ROM_PTR(&mod_boot_play_obj) },
    { MP_ROM_QSTR(MP_QSTR_boot_held), MP_ROM_PTR(&mod_boot_held_obj) },
    #if MOY_KERNEL_BOOT_PLAY
    { MP_ROM_QSTR(MP_QSTR_boot_anim), MP_ROM_PTR(&mod_boot_anim_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_boot_play_wait), MP_ROM_PTR(&mod_boot_play_wait_obj) },
    { MP_ROM_QSTR(MP_QSTR_card), MP_ROM_PTR(&mod_card_obj) },
    #ifdef MOY_KERNEL_PANEL
    { MP_ROM_QSTR(MP_QSTR_screen), MP_ROM_PTR(&mod_screen_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_mode), MP_ROM_PTR(&mod_mode_obj) },
    { MP_ROM_QSTR(MP_QSTR_test), MP_ROM_PTR(&mod_test_obj) },
    { MP_ROM_QSTR(MP_QSTR_feed), MP_ROM_PTR(&mod_feed_obj) },
    { MP_ROM_QSTR(MP_QSTR_build), MP_ROM_PTR(&mod_build_obj) },
    { MP_ROM_QSTR(MP_QSTR_rest), MP_ROM_PTR(&mod_rest_obj) },
    { MP_ROM_QSTR(MP_QSTR_watchdog), MP_ROM_PTR(&mod_watchdog_obj) },
};
static MP_DEFINE_CONST_DICT(moy_kernel_globals, moy_kernel_globals_table);

const mp_obj_module_t moy_kernel_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_kernel_globals,
};
MP_REGISTER_MODULE(MP_QSTR_moy_kernel, moy_kernel_module);

// ---- moy_crash ----------------------------------------------------------------

static void put(mp_obj_t d, qstr k, mp_obj_t v) {
    mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(k), v);
}

static mp_obj_t str_of(const char *s) {
    return mp_obj_new_str(s, strlen(s));
}

static mp_obj_t rec_dict(const moy_crash_rec_t *r) {
    if (r == NULL) {
        return mp_const_none;
    }
    mp_obj_t d = mp_obj_new_dict(15);
    put(d, MP_QSTR_kind, str_of(moy_crash_kind_name(r->kind)));
    put(d, MP_QSTR_task, str_of(r->task));
    put(d, MP_QSTR_id, r->id[0] ? str_of(r->id) : mp_const_none);
    put(d, MP_QSTR_role, str_of(moy_crash_role_name(r->role)));
    put(d, MP_QSTR_what, str_of(r->what));
    put(d, MP_QSTR_pid, r->pid ? mp_obj_new_int_from_uint(r->pid) : mp_const_none);
    put(d, MP_QSTR_reset, str_of(moy_kernel_reset_name(r->reset)));
    put(d, MP_QSTR_pc, mp_obj_new_int_from_uint(r->pc));
    put(d, MP_QSTR_cause, mp_obj_new_int_from_uint(r->cause));
    put(d, MP_QSTR_addr, mp_obj_new_int_from_uint(r->addr));
    mp_obj_t bt[4];
    for (int i = 0; i < 4; i++) {
        bt[i] = mp_obj_new_int_from_uint(r->bt[i]);
    }
    put(d, MP_QSTR_bt, mp_obj_new_list(4, bt));
    put(d, MP_QSTR_core, MP_OBJ_NEW_SMALL_INT(r->core));
    put(d, MP_QSTR_boot, mp_obj_new_int_from_uint(r->boot));
    put(d, MP_QSTR_uptime_ms, mp_obj_new_int_from_uint(r->uptime_ms));
    put(d, MP_QSTR_build, mp_obj_new_int_from_uint(r->build));
    return d;
}

static mp_obj_t mod_arm(mp_obj_t role, mp_obj_t id) {
    mp_int_t r = mp_obj_get_int(role);
    if (r != MOY_ROLE_APP && r != MOY_ROLE_WALLPAPER && r != MOY_ROLE_GAME) {
        mp_raise_ValueError(MP_ERROR_TEXT("role: 1 (app), 2 (wallpaper) or 3 (game)"));
    }
    moy_kernel_arm((int)r, id == mp_const_none ? NULL : mp_obj_str_get_str(id));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_arm_obj, mod_arm);

static mp_obj_t mod_last(void) {
    return rec_dict(moy_kernel_last_crash());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_last_obj, mod_last);

static mp_obj_t mod_take(void) {
    return rec_dict(moy_kernel_take_crash());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_take_obj, mod_take);

// dump() -> the size of the core dump a panic wrote to flash, or None;
// clear_dump() -> True once it is erased.
static mp_obj_t mod_dump(void) {
    uint32_t n = moy_kernel_dump();
    return n ? mp_obj_new_int_from_uint(n) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_dump_obj, mod_dump);

static mp_obj_t mod_clear_dump(void) {
    return mp_obj_new_bool(moy_kernel_dump_clear());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_clear_dump_obj, mod_clear_dump);

// crash_limit([n]) -> (limit, crashes): the console's crashes in a row that open
// the recovery console (0 never), set first with `n` (0..32), and the count.
static mp_obj_t mod_limit(size_t n_args, const mp_obj_t *args) {
    int count = 0;
    int lim = moy_kernel_crash_limit(n_args ? (int)mp_obj_get_int(args[0]) : -1, &count);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(lim), MP_OBJ_NEW_SMALL_INT(count)};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_limit_obj, 0, 1, mod_limit);

static mp_obj_t mod_panic(size_t n_args, const mp_obj_t *args) {
    const char *h = mp_obj_str_get_str(args[0]);
    if (strcmp(h, "fault") != 0 && strcmp(h, "abort") != 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("panic: 'fault' or 'abort'"));
    }
    uint32_t us = n_args > 1 ? (uint32_t)mp_obj_get_int(args[1]) : 0u;
    moy_kernel_test_crash(strcmp(h, "abort") == 0, us);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_panic_obj, 1, 2, mod_panic);

static const mp_rom_map_elem_t moy_crash_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_crash) },
    { MP_ROM_QSTR(MP_QSTR_arm), MP_ROM_PTR(&mod_arm_obj) },
    { MP_ROM_QSTR(MP_QSTR_last), MP_ROM_PTR(&mod_last_obj) },
    { MP_ROM_QSTR(MP_QSTR_take), MP_ROM_PTR(&mod_take_obj) },
    { MP_ROM_QSTR(MP_QSTR_panic), MP_ROM_PTR(&mod_panic_obj) },
    { MP_ROM_QSTR(MP_QSTR_crash_limit), MP_ROM_PTR(&mod_limit_obj) },
    { MP_ROM_QSTR(MP_QSTR_dump), MP_ROM_PTR(&mod_dump_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear_dump), MP_ROM_PTR(&mod_clear_dump_obj) },
    { MP_ROM_QSTR(MP_QSTR_APP), MP_ROM_INT(MOY_ROLE_APP) },
    { MP_ROM_QSTR(MP_QSTR_WALLPAPER), MP_ROM_INT(MOY_ROLE_WALLPAPER) },
    { MP_ROM_QSTR(MP_QSTR_GAME), MP_ROM_INT(MOY_ROLE_GAME) },
};
static MP_DEFINE_CONST_DICT(moy_crash_globals, moy_crash_globals_table);

const mp_obj_module_t moy_crash_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_crash_globals,
};
MP_REGISTER_MODULE(MP_QSTR_moy_crash, moy_crash_module);
