// The kernel's two small bindings (moy_kernel.c has the design):
//
//   moy_kernel.boot_ok()           the console painted its first frame
//   moy_kernel.boot_failed(text)   what the console's failed boot said
//   moy_kernel.mode()              'start', 'safe' or 'repl'
//   moy_kernel.test(kind)          DEV: 'vm_start', 'heap' or 'wake' on the next boot; restarts
//   moy_kernel.build()             this image: its ELF's SHA-256's first four bytes
//   moy_kernel.feed()              a console's frame or a Zero's turn: feeds the task watchdog (#160)
//   moy_kernel.rest()              the frame loop ended: nothing feeds it now
//   moy_kernel.watchdog([reset])   (armed, timeout_ms, max_gap_ms, frames)
//   moy_kernel.kstop(n)            DEV: n soft resets of the VM, heaps printed
//   moy_kernel.lit()               ms after the app's start the kernel lit the logo, or None
//   moy_kernel.light()             (what the panel's light read as it was first lit, and reads now)
//   moy_kernel.app()               ms after a power-on app_main began (RTC clock), or None
//   moy_kernel.start()             'boot', or 'return' after a VM stop
//   moy_kernel.game(light, n, crc) a P4's: restart into one game (moy_game_back.h)
//   moy_kernel.game_back()         a P4's: how that game ended, or None
//   moy_kernel.stop()              the loop ends at this frame and the VM stops
//                                  for the run the Player launched
//   moy_kernel.resume([text])      the resume record: set it, or read it (None)
//   moy_kernel.stamp(part)         the console's part of the start: 2 IMPORTS,
//                                  3 WS, 4 WIRED (moy_kernel.h's MOY_STAMP_*)
//   moy_kernel.stamps()            the start's six stamps, ms after the app's start
//                                  (None: not reached): exit, vm, imports, ws,
//                                  wired, frame
//   moy_kernel.kpool()             (high-water bytes, misses, bytes, the high
//                                  water less THE CABLE'S RING, moy_kernel.h,
//                                  bytes in use)
//                                  of the kernel's small-block pool, THE REGION
//                                  (moy_kmem.h), None on a board that keeps none
//   moy_kernel.netpool()           (high-water bytes, misses, bytes, bytes in
//                                  use) of the net's
//                                  pool (moy_netpool.h), None without one
//   moy_kernel.kmem_mark()         THE MARK (moy_kmem.h): a board's start ends
//                                  here (the consoles' first frame marks it)
//   moy_kernel.kalloc_late()       (lost, [(ra, bytes, life), ...]): the RUN,
//                                  BRIEF and BOARD blocks made after the mark
//                                  that are alive (life moy_life_t's number),
//                                  None before it
//   moy_kernel.gc_islands(min_free=4096)   THE GC WALK (moy_gcwalk.c; an address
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
//   moy_kernel.sram_dip([on])     the least internal SRAM free at one moment, sampled, and the
//                                 heap's refusals (mod_sram_dip)
//   moy_kernel.stack_watch(on)     True: the VM task's stack low-water
//                                  restarts now; False: the least of it left
//                                  free since (bytes)
//   moy_kernel.end_irqs(ns)        THE RUN'S INTERRUPTS: every machine.Timer
//                                  and Pin.irq whose callback is a function
//                                  of `ns`, a namespace or a module, ends, and what the
//                                  scheduler holds of them runs nothing; how
//                                  many ended
//   moy_kernel.threads()           whether a `_thread` lives
//   moy_kernel.unconfirmed()       whether this image is an update that has not
//                                  confirmed itself: a restart now goes back
//   moy_kernel.time_imports(rows)  DEV: the memory census's import timer
//                                  (device/mem_census.py), installed as
//                                  builtins.__import__ by the census
//
//   moy_crash.arm(role, id)        the ledger's OPEN id (None clears), into RTC
//   moy_crash.last()               the last record this board made, or None
//   moy_crash.take()               this boot's fresh record, once, or None
//   moy_crash.fresh()              the same, and it stays to take
//   moy_crash.opened()             somebody opened a cart or an app this boot
//   moy_crash.service(pid)         service `pid` starts now
//   moy_crash.backdrop(id)         the wallpaper cart the desk runs, or the
//                                  front page in its first minute (None: none)
//   moy_crash.armed()             (role, id, pid) a crash now would name, or None
//   moy_crash.crash_limit([n])     (limit, crashes): the console's crashes in a
//                                  row that open the recovery console, set first
//   moy_crash.dump()               the core dump's size in flash, or None
//   moy_crash.clear_dump()         erase it: True once it is gone
//   moy_crash.panic(how[, us])     DEV: 'fault' (a store to 0) or 'abort', now or
//                                  `us` from now while the caller goes on

#include <string.h>

#include "py/gc.h"
#include "py/runtime.h"
#include "py/objmodule.h"
#include "py/objstr.h"
#include "py/objtype.h"
#include "py/builtin.h"
#include "py/mphal.h"
#include "py/mpthread.h"

#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "esp_private/freertos_debug.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"

#include "moy_board.h"
#include "moy_boot.h"
#include "moy_screen.h"
#include "moy_boot_anim.h"
#include "moy_crash.h"
#include "moy_game_back.h"
#include "moy_kernel.h"
#include "moy_netpool.h"
#include "moy_kmem.h"
#include "moy_trial.h"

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

static mp_obj_t mod_light(void) {
    mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(moy_kernel_lit_at()),
                      MP_OBJ_NEW_SMALL_INT(moy_kernel_light_now()) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_light_obj, mod_light);

static mp_obj_t mod_app(void) {
    uint32_t ms = moy_kernel_app_ms();
    return ms ? mp_obj_new_int_from_uint(ms) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_app_obj, mod_app);
static MP_DEFINE_CONST_FUN_OBJ_0(mod_boot_ok_obj, mod_boot_ok);

static mp_obj_t mod_unconfirmed(void) {
    return mp_obj_new_bool(moy_kernel_unconfirmed());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_unconfirmed_obj, mod_unconfirmed);

#if MOY_TRIAL
// -- an image on trial (moy_trial.h) --------------------------------------------

// trial() -> (phase, why, starts, seconds since this start, seconds a start
// has, what its restarts cost, of how much, whether it cannot go back).
static mp_obj_t mod_trial(void) {
    moy_trial_info_t t;
    moy_trial_info(&t);
    mp_obj_t v[8] = {
        MP_OBJ_NEW_SMALL_INT(t.phase), MP_OBJ_NEW_SMALL_INT(t.why),
        MP_OBJ_NEW_SMALL_INT(t.starts), mp_obj_new_int_from_uint(t.s),
        MP_OBJ_NEW_SMALL_INT(MOY_TRIAL_S), MP_OBJ_NEW_SMALL_INT(t.given),
        MP_OBJ_NEW_SMALL_INT(MOY_TRIAL_BUDGET), mp_obj_new_bool(t.held),
    };
    return mp_obj_new_tuple(8, v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_trial_obj, mod_trial);

static mp_obj_t trial_answer(int rc) {
    if (rc != 0) {
        mp_raise_OSError(-rc);
    }
    return mp_const_none;
}

static const uint8_t *trial_hash(mp_obj_t o) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, MP_BUFFER_READ);
    if (b.len != 32) {
        mp_raise_ValueError(MP_ERROR_TEXT("a hash is 32 bytes"));
    }
    return b.buf;
}

// trial_arm(new_elf, old_sha, old_size): the image to try, and the running
// one's copy on the card; trial_arm() takes it back.
static mp_obj_t mod_trial_arm(size_t n, const mp_obj_t *a) {
    if (n == 0) {
        return trial_answer(moy_trial_disarm());
    }
    if (n != 3) {
        mp_raise_TypeError(NULL);
    }
    return trial_answer(moy_trial_arm(trial_hash(a[0]), trial_hash(a[1]),
        (uint32_t)mp_obj_get_int_truncated(a[2])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_trial_arm_obj, 0, 3, mod_trial_arm);

static mp_obj_t mod_trial_keep(void) {
    return trial_answer(moy_trial_keep());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_trial_keep_obj, mod_trial_keep);

// trial_end(why): the previous image back now; raises where it cannot go back.
static mp_obj_t mod_trial_end(mp_obj_t why) {
    return trial_answer(moy_trial_end(mp_obj_get_int(why)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_trial_end_obj, mod_trial_end);
#endif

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
// The ways the screen stands: a name for each quarter and way up.
static mp_obj_t screen_name(bool turned, bool flipped) {
    const bool portrait = (MOY_KERNEL_PANEL_H > MOY_KERNEL_PANEL_W) != turned;
    if (flipped) {
        return MP_OBJ_NEW_QSTR(portrait ? MP_QSTR_portrait_flipped : MP_QSTR_landscape_flipped);
    }
    return MP_OBJ_NEW_QSTR(portrait ? MP_QSTR_portrait : MP_QSTR_landscape);
}

// screen_ways() -> the names screen() takes on this board, its own first: its
// board.toml's [panel] orientations, each the other way up too where the panel
// flips; one name where it does neither.
static mp_obj_t mod_screen_ways(void) {
    mp_obj_t got[4];
    size_t n = 0;
    for (int t = 0; t <= (moy_board()->turns ? 1 : 0); t++) {
        for (int f = 0; f <= (moy_board()->flips ? 1 : 0); f++) {
            got[n++] = screen_name(t != 0, f != 0);
        }
    }
    return mp_obj_new_tuple(n, got);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_screen_ways_obj, mod_screen_ways);

// screen_now() -> the way this start's screen stands.
static mp_obj_t mod_screen_now(void) {
    return screen_name(moy_kernel_turned(), moy_kernel_flipped());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_screen_now_obj, mod_screen_now);

// screen_native() -> "portrait" or "landscape": the quarter this glass scans
// by itself, whose pictures need no turn.
static mp_obj_t mod_screen_native(void) {
    return screen_name(MOY_KERNEL_PANEL_NATIVE_TURNED, false);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_screen_native_obj, mod_screen_native);

// screen() -> the way the next start's screen stands; screen(name), one of
// screen_ways(), keeps it (moy_screen.h): whether it wrote.
static mp_obj_t mod_screen(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        return screen_name(moy_kernel_turn_kept() == 1, moy_kernel_flip_kept() == 1);
    }
    for (int t = 0; t <= (moy_board()->turns ? 1 : 0); t++) {
        for (int f = 0; f <= (moy_board()->flips ? 1 : 0); f++) {
            if (mp_obj_equal(args[0], screen_name(t != 0, f != 0))) {
                bool turn = moy_kernel_turn_keep(t != 0), flip = moy_kernel_flip_keep(f != 0);
                return mp_obj_new_bool(turn || flip);
            }
        }
    }
    mp_raise_ValueError(MP_ERROR_TEXT("one of screen_ways()"));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_screen_obj, 0, 1, mod_screen);

// screen_rot() -> this start's moy_kernel_screen_rot, the compositor's angle
// (device/p4_desktop.py).
static mp_obj_t mod_screen_rot(void) {
    return MP_OBJ_NEW_SMALL_INT(moy_kernel_screen_rot());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_screen_rot_obj, mod_screen_rot);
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

#pragma weak moy_lcd_card_gate
static mp_obj_t mod_test(mp_obj_t kind) {
    const char *k = mp_obj_str_get_str(kind);
    if (strcmp(k, "vm_start") == 0) {
        moy_kernel_test_restart(MOY_TEST_VM_START);
    } else if (strcmp(k, "heap") == 0) {
        moy_kernel_test_restart(MOY_TEST_HEAP);
    } else if (strcmp(k, "wake") == 0) {
        moy_kernel_test_restart(MOY_TEST_WAKE);
    } else if (strcmp(k, "turn") == 0 && moy_lcd_card_gate != NULL) {
        moy_kernel_test_restart(MOY_TEST_TURN);
    } else if (strcmp(k, "hang") == 0) {
        moy_kernel_test_restart(MOY_TEST_HANG);
    } else if (strcmp(k, "lock") == 0) {
        moy_kernel_lock();
    #if CONFIG_IDF_TARGET_ESP32P4
    } else if (strcmp(k, "sync") == 0) {
        moy_kernel_test_sync();
    #endif
    }
    mp_raise_ValueError(MP_ERROR_TEXT("test: 'vm_start', 'heap', 'wake', 'turn', 'hang', 'lock' or 'sync'"));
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
    mp_obj_t t[5] = { mp_obj_new_int_from_uint(high), mp_obj_new_int_from_uint(misses),
                      mp_obj_new_int_from_uint(size),
                      mp_obj_new_int_from_uint(moy_kpool_high_less_ring(high)),
                      mp_obj_new_int_from_uint(moy_kpool_used()) };
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_kpool_obj, mod_kpool);

// netpool() -> (high-water bytes, misses, bytes, bytes in use), or None
// (moy_netpool.h).
static mp_obj_t mod_netpool(void) {
    #ifdef MOY_NETPOOL
    size_t size, used, high;
    uint32_t misses;
    if (moy_netpool_stats(&size, &used, &high, &misses)) {
        mp_obj_t t[4] = { mp_obj_new_int_from_uint(high), mp_obj_new_int_from_uint(misses),
                          mp_obj_new_int_from_uint(size), mp_obj_new_int_from_uint(used) };
        return mp_obj_new_tuple(4, t);
    }
    #endif
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_netpool_obj, mod_netpool);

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

// sram_dip([on]) -> True, or with no argument (the least internal free, the
// least largest block, the samples, the refused requests since the boot, the
// last one's size, its caps): moy_kmem.h's sampler and its count.
static mp_obj_t mod_sram_dip(size_t n_args, const mp_obj_t *a) {
    if (n_args > 0) {
        return mp_obj_new_bool(moy_kmem_sample(mp_obj_is_true(a[0])));
    }
    moy_kmem_dip_t d;
    moy_kmem_dip(&d);
    uint32_t size, caps, n = moy_kmem_refused(&size, &caps);
    mp_obj_t t[6] = {
        mp_obj_new_int_from_uint(d.free), mp_obj_new_int_from_uint(d.block),
        mp_obj_new_int_from_uint(d.samples), mp_obj_new_int_from_uint(n),
        mp_obj_new_int_from_uint(size), mp_obj_new_int_from_uint(caps),
    };
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_sram_dip_obj, 0, 1, mod_sram_dip);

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

// sram_pool() -> the bytes of internal SRAM ESP-IDF took from the heap at boot
// for DMA and registered as a heap of its own (esp_psram_extram_reserve_dma_pool):
// heap_caps_get_info counts them in both. 0 on a board without PSRAM.
static mp_obj_t mod_sram_pool(void) {
    #if CONFIG_SPIRAM_USE_MALLOC && CONFIG_SPIRAM_MALLOC_RESERVE_INTERNAL
    return MP_OBJ_NEW_SMALL_INT(CONFIG_SPIRAM_MALLOC_RESERVE_INTERNAL);
    #else
    return MP_OBJ_NEW_SMALL_INT(0);
    #endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_sram_pool_obj, mod_sram_pool);

// kalloc_sites(psram=False) -> [(ra, bytes, blocks, spare)], the internal SRAM
// moy_kalloc's blocks hold now (`psram` True or 1: every PSRAM block the
// ledger booked; 2: those outside the region) by the code that asked
// (moy_kmem.h, moy_kmem_sites; `spare` the bytes in caches the ledger may
// drop), or None on a board that keeps no table.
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
        mp_obj_t t[4] = { mp_obj_new_int_from_uint(rows[i].ra),
                          mp_obj_new_int_from_uint(rows[i].bytes),
                          mp_obj_new_int_from_uint(rows[i].blocks),
                          mp_obj_new_int_from_uint(rows[i].spare) };
        mp_obj_list_append(l, mp_obj_new_tuple(4, t));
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

// THE GC WALK: moy_gcwalk.c, one body with the host's.
#include "moy_gcwalk.h"

// -- the run's interrupts --------------------------------------------------------
//
// A cart's own machine.Timer or Pin.irq belongs to the port, which knows no
// runs: closed, the cart's namespace is emptied and the callback raises at
// every tick. A callback is the run's by the globals of its function: a
// function, a method, a lambda or a closure the cart wrote, or an object of a
// class whose __call__ it wrote. One that has none (a built-in) or another
// module's is not known for the run's and goes on, as the shell's and a
// service's do. An image with no screen has no Player, and no run.
#if MOY_KERNEL_SCR
#include "driver/gpio.h"
#include "machine_timer.h"

static bool of_run(mp_obj_t fn, mp_obj_t ns) {
    if (fn == MP_OBJ_NULL || fn == mp_const_none) {
        return false;
    }
    mp_obj_t got[2];
    // An object's own lookup may be Python: its class is asked instead.
    if (mp_obj_is_instance_type(mp_obj_get_type(fn))) {
        mp_load_method_maybe(MP_OBJ_FROM_PTR(mp_obj_get_type(fn)), MP_QSTR___call__, got);
        fn = got[0];
        if (fn == MP_OBJ_NULL || mp_obj_is_instance_type(mp_obj_get_type(fn))) {
            return false;
        }
    }
    mp_load_method_maybe(fn, MP_QSTR___globals__, got);
    return got[0] == ns;
}

static mp_obj_t mod_irq_ended(mp_obj_t arg) {
    (void)arg;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_irq_ended_obj, mod_irq_ended);

static mp_obj_t mod_end_irqs(mp_obj_t ns) {
    int n = 0;
    if (mp_obj_is_type(ns, &mp_type_module)) {
        ns = MP_OBJ_FROM_PTR(((mp_obj_module_t *)MP_OBJ_TO_PTR(ns))->globals);
    }
    for (machine_timer_obj_t *t = MP_STATE_PORT(machine_timer_obj_head); t != NULL; t = t->next) {
        if (t->handle != NULL && of_run(t->callback, ns)) {
            mp_obj_t end[2];
            mp_load_method(MP_OBJ_FROM_PTR(t), MP_QSTR_deinit, end);
            mp_call_method_n_kw(0, 0, end);
            t->callback = mp_const_none;
            n++;
        }
    }
    for (int i = 0; i < GPIO_PIN_COUNT; i++) {
        if (GPIO_IS_VALID_GPIO(i) && of_run(MP_STATE_PORT(machine_pin_irq_handler)[i], ns)) {
            gpio_isr_handler_remove(i);
            MP_STATE_PORT(machine_pin_irq_handler)[i] = MP_OBJ_NULL;
            n++;
        }
    }
    // An interrupt adds behind these; only a holder of the GIL takes them.
    for (int k = 0; k < MP_STATE_VM(sched_len); k++) {
        mp_sched_item_t *q = &MP_STATE_VM(sched_queue)[(MP_STATE_VM(sched_idx) + k) & (MICROPY_SCHEDULER_DEPTH - 1)];
        if (of_run(q->func, ns)) {
            q->func = MP_OBJ_FROM_PTR(&mod_irq_ended_obj);
        }
    }
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_end_irqs_obj, mod_end_irqs);
#endif

bool moy_kernel_py_threads(void) {
    return xTaskGetHandle("mp_thread") != NULL;
}

static mp_obj_t mod_threads(void) {
    return mp_obj_new_bool(moy_kernel_py_threads());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_threads_obj, mod_threads);

#ifdef MOY_GAME_STARTS
// game(light, n, crc) restarts into a game's start over the launch file of n
// bytes the console wrote (moy_game_back.h). Returns only where it cannot.
static mp_obj_t mod_game(mp_obj_t light, mp_obj_t n, mp_obj_t crc) {
    moy_game_go(mp_obj_get_int(light), (uint32_t)mp_obj_get_int(n),
                (uint32_t)mp_obj_get_int_truncated(crc));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_game_obj, mod_game);

// game_back() -> how the game's start this one comes from ended, (state, end,
// code, err, ms, and what its pause card set, -1 where nothing: the volume, the
// brightness, the stick on top 1 or beside 0); None for any other start.
static mp_obj_t mod_game_back(void) {
    const moy_game_back_t *b = moy_game_back();
    if (b->state == MOY_BACK_NONE || moy_l2_is_game()) {
        return mp_const_none;
    }
    mp_obj_t t[8] = {
        MP_OBJ_NEW_SMALL_INT(b->state), MP_OBJ_NEW_SMALL_INT(b->end), mp_obj_new_int(b->code),
        mp_obj_new_str(b->err, strlen(b->err)), mp_obj_new_int_from_uint(b->left_ms),
        MP_OBJ_NEW_SMALL_INT(b->volume - 1), MP_OBJ_NEW_SMALL_INT(b->bright - 1),
        MP_OBJ_NEW_SMALL_INT(b->pad - 1),
    };
    return mp_obj_new_tuple(8, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_game_back_obj, mod_game_back);
#endif

static const mp_rom_map_elem_t moy_kernel_globals_table[] = {
    #ifdef MOY_GAME_STARTS
    { MP_ROM_QSTR(MP_QSTR_game), MP_ROM_PTR(&mod_game_obj) },
    { MP_ROM_QSTR(MP_QSTR_game_back), MP_ROM_PTR(&mod_game_back_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_kalloc_sites), MP_ROM_PTR(&mod_kalloc_sites_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram_pool), MP_ROM_PTR(&mod_sram_pool_obj) },
    { MP_ROM_QSTR(MP_QSTR_kalloc_late), MP_ROM_PTR(&mod_kalloc_late_obj) },
    { MP_ROM_QSTR(MP_QSTR_kmem_mark), MP_ROM_PTR(&mod_kmem_mark_obj) },
    { MP_ROM_QSTR(MP_QSTR_gc_islands), MP_ROM_PTR(&moy_gcwalk_islands_obj) },
    { MP_ROM_QSTR(MP_QSTR_gc_objs), MP_ROM_PTR(&moy_gcwalk_objs_obj) },
    { MP_ROM_QSTR(MP_QSTR_gc_refs), MP_ROM_PTR(&moy_gcwalk_refs_obj) },
    { MP_ROM_QSTR(MP_QSTR_bands), MP_ROM_PTR(&mod_bands_obj) },
    { MP_ROM_QSTR(MP_QSTR_tasks), MP_ROM_PTR(&mod_tasks_obj) },
    #if MOY_KERNEL_SCR
    { MP_ROM_QSTR(MP_QSTR_end_irqs), MP_ROM_PTR(&mod_end_irqs_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_threads), MP_ROM_PTR(&mod_threads_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram_watch), MP_ROM_PTR(&mod_sram_watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram_dip), MP_ROM_PTR(&mod_sram_dip_obj) },
    { MP_ROM_QSTR(MP_QSTR_stack_watch), MP_ROM_PTR(&mod_stack_watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_kpool), MP_ROM_PTR(&mod_kpool_obj) },
    { MP_ROM_QSTR(MP_QSTR_netpool), MP_ROM_PTR(&mod_netpool_obj) },
    { MP_ROM_QSTR(MP_QSTR_landing), MP_ROM_PTR(&mod_landing_obj) },
    { MP_ROM_QSTR(MP_QSTR_svc_pool), MP_ROM_PTR(&mod_svc_pool_obj) },
    { MP_ROM_QSTR(MP_QSTR_time_imports), MP_ROM_PTR(&mod_time_imports_obj) },
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_kernel) },
    { MP_ROM_QSTR(MP_QSTR_boot_ok), MP_ROM_PTR(&mod_boot_ok_obj) },
    #if MOY_TRIAL
    { MP_ROM_QSTR(MP_QSTR_trial), MP_ROM_PTR(&mod_trial_obj) },
    { MP_ROM_QSTR(MP_QSTR_trial_arm), MP_ROM_PTR(&mod_trial_arm_obj) },
    { MP_ROM_QSTR(MP_QSTR_trial_keep), MP_ROM_PTR(&mod_trial_keep_obj) },
    { MP_ROM_QSTR(MP_QSTR_trial_end), MP_ROM_PTR(&mod_trial_end_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_unconfirmed), MP_ROM_PTR(&mod_unconfirmed_obj) },
    { MP_ROM_QSTR(MP_QSTR_kstop), MP_ROM_PTR(&mod_kstop_obj) },
    { MP_ROM_QSTR(MP_QSTR_lit), MP_ROM_PTR(&mod_lit_obj) },
    { MP_ROM_QSTR(MP_QSTR_light), MP_ROM_PTR(&mod_light_obj) },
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
    { MP_ROM_QSTR(MP_QSTR_screen_ways), MP_ROM_PTR(&mod_screen_ways_obj) },
    { MP_ROM_QSTR(MP_QSTR_screen_now), MP_ROM_PTR(&mod_screen_now_obj) },
    { MP_ROM_QSTR(MP_QSTR_screen_native), MP_ROM_PTR(&mod_screen_native_obj) },
    { MP_ROM_QSTR(MP_QSTR_screen_rot), MP_ROM_PTR(&mod_screen_rot_obj) },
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
    mp_obj_t d = mp_obj_new_dict(16);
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
    put(d, MP_QSTR_alone, mp_obj_new_bool(r->alone));
    put(d, MP_QSTR_young, mp_obj_new_bool(r->young));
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

static mp_obj_t mod_armed(void) {
    const char *id;
    uint32_t pid;
    int role = moy_kernel_armed(&id, &pid);
    if (role == MOY_ROLE_NONE) {
        return mp_const_none;
    }
    mp_obj_t t[3] = { mp_obj_new_str_from_cstr(moy_crash_role_name(role)),
                      mp_obj_new_str_from_cstr(id),
                      mp_obj_new_int_from_uint(pid) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_armed_obj, mod_armed);

static mp_obj_t mod_last(void) {
    return rec_dict(moy_kernel_last_crash());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_last_obj, mod_last);

static mp_obj_t mod_take(void) {
    return rec_dict(moy_kernel_take_crash());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_take_obj, mod_take);

static mp_obj_t mod_fresh(void) {
    return rec_dict(moy_kernel_fresh_crash());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_fresh_obj, mod_fresh);

static mp_obj_t mod_opened(void) {
    moy_kernel_opened();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_opened_obj, mod_opened);

static mp_obj_t mod_service(mp_obj_t pid) {
    moy_kernel_service((uint32_t)mp_obj_get_int(pid));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_service_obj, mod_service);

static mp_obj_t mod_backdrop(mp_obj_t id) {
    moy_kernel_backdrop(id == mp_const_none ? NULL : mp_obj_str_get_str(id));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_backdrop_obj, mod_backdrop);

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
    { MP_ROM_QSTR(MP_QSTR_armed), MP_ROM_PTR(&mod_armed_obj) },
    { MP_ROM_QSTR(MP_QSTR_last), MP_ROM_PTR(&mod_last_obj) },
    { MP_ROM_QSTR(MP_QSTR_take), MP_ROM_PTR(&mod_take_obj) },
    { MP_ROM_QSTR(MP_QSTR_fresh), MP_ROM_PTR(&mod_fresh_obj) },
    { MP_ROM_QSTR(MP_QSTR_opened), MP_ROM_PTR(&mod_opened_obj) },
    { MP_ROM_QSTR(MP_QSTR_service), MP_ROM_PTR(&mod_service_obj) },
    { MP_ROM_QSTR(MP_QSTR_backdrop), MP_ROM_PTR(&mod_backdrop_obj) },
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
