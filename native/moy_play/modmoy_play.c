// The module `moy_play`: the kernel's Player as a VM sees it
// (native/moy_play/moy_play.h). runtime/host/moy_play.py is the same
// module on CPython, by ctypes, name for name:
//
//   Tick()            the tick model (moy_tick.h), one per run:
//     start(rate[, steady]), steady_mode(on), uncap_mode(on), note_tick(s),
//     plan(dt) -> draw, cycle(div), fits(div); its state as attributes --
//     rate, period, tick_ms, steady, uncapped, div, n, draw, ticks, draws,
//     misses, tick_cost, draw_frame, tick_frame, late, probing
//   MAX_CATCHUP, MAX_DIV  the model's integer bounds (the CPython module
//                         adds its real-valued constants)
//   census(path)      the VM-free rule (moy_play_vm_free_at) over the cart folder
//                     at `path`, as the store's C reads its catalogue entry:
//                     (runtime, vm_free, why), or None when it is no cart.
//                     This image's runtime map has a "lua" row where moycore is
//                     built (MOY_WITH_LUA) and a "wasm" row where the engine is
//                     (MOY_WASM).
//
// The Player (moy_play.h), the VM's alone -- on CPython the host's runs are
// device/moycore_glue.py's over runtime/host/moycore.py:
//
//   launch(path, paced[, flags]) -> run   the cart's verdict and its runtime's
//                                row; flags HOME, UNSIGNED feed the stop verdict
//   bind(run, input, audio, tick) its input table, audio session, Tick
//   open(run)                    the row's check that its runtime is open
//   frame(run, ticks, dt, render, x, y, touch) -> QUIT | VIEW
//   end(run[, why]), info([run]), current(), runs(), mute(run, on), pmem_off(run), stack()
//   guest(pid, rate, fn, *args)  fn(*args) as a tick of Python run `pid` (rate
//                                -1: its start), named in the crash record and
//                                under the runaway watch, which raises Stuck
//   watch(ms)                    the runaway watch's budget for the next
//                                launch, 0 its slots' rule (a test's lever)
//   QUIT, VIEW (a frame's bits); END_QUIT, END_CRASH (an end's why)
//
// THE SHARES' ROWS (moy_play.h), every image:
//
//   shares([board]) -> (procs, media, rings, elf, lanes) in bytes, None for
//                     an absent row; None for no line (a build that names
//                     none, or a board no line has). No board: the image's.
//   share_held(row)   the bytes a row's takers hold
//   kill_below(held)  the kill threshold with the running set holding `held`
//                     of PROCS, None with no line
//
// THE SRAM BUDGET (moy_play.h), every image:
//
//   sram([board]) -> (floor, display, radio, audio, lua, svcs, kernel) in
//                     bytes, None for an absent row; None for no line
//   sram_fit(row[, free]) -> whether a start of `row`'s owner fits the
//                     floor with `free` bytes free (default: the internal
//                     heap's now); True with no line
//   sram_hold(n)     a test's lever: n bytes of the internal heap held (0:
//                     given back); the bytes held
//
// THE COMPILED CART'S FILES (moy_play.h), every image:
//
//   module(path, main, chip, format) -> (file, interp, size), or None when
//                    main.wasm is not there: the module this console loads
//                    for the cart in folder `path`, found by name
//   wasm_head(file)  main.wasm's bytes to the end of its memory section
//   sha(file)        a file's SHA-256 as 64 hex digits
//   retry(err)       moy_play_retry: None where the engine's refusal of that
//                    module stands, else why main.wasm runs on the
//                    interpreter instead: "missing", "unsigned", "firmware"
//
// The radio link and its lockstep session (modmoy_match.c has the list):
//
//   Match(...)       the kernel's link; seed_of(seed, frame)
//
// The map's "python" row is registered with the Lua and wasm ones: a VM is
// what imports this module.

#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"
#include "py/objexcept.h"
#include "py/objtuple.h"
#include "py/mphal.h"

#include "moy_cat.h"
#include "moy_chrome.h"
#include "moy_play.h"
#include "moy_proc.h"
#include "moy_rt.h"
#include "moy_tick.h"
#include "moy_input.h"
#include "moy_kmem.h"

#if MICROPY_KBD_EXCEPTION
// A Ctrl-C the serial ISR scheduled for the VM (docs/history/kernel_cartpath_2026-10.md
// §9 decision 4): the run in front ends with why SERIAL, and the console's
// next upcall raises the interrupt as it does with no run in front.
bool moy_play_interrupt_pending(void) {
    return MP_STATE_MAIN_THREAD(mp_pending_exception)
           == MP_OBJ_FROM_PTR(&MP_STATE_VM(mp_kbd_exception));
}
#endif

// The VM is going (native/moy_kernel's soft reset): the run it never ended
// ends here, as the Player ends a run -- why SERIAL, its books frozen and its
// rows returned.
// A stop for the run (moy_kernel_stop): the run is the kernel's from here,
// launched and not loaded, and it is not ended.
#include "moy_kernel.h"
#pragma weak moy_kernel_stop_pending
// Its runtime closes first, where the image has moycore.
#if __has_include("moycore_run.h")
#include "moycore_run.h"
#else
void moycore_vm_stop(void);
#endif
#pragma weak moycore_vm_stop

void moy_play_vm_stop(void) {
    if (moycore_vm_stop != NULL) {
        moycore_vm_stop();
    }
    // Every run ends with the VM, but the one a stop is for (MOY_STOP_RUN):
    // the kernel's from here.
    uint32_t keep = moy_kernel_stop_pending != NULL && moy_kernel_stop_pending() == 2
                    ? moy_play_current() : 0u;
    for (uint32_t i = 0; i < MOY_PLAY_RUNS; i++) {
        uint32_t run = moy_play_run_at(i);
        if (run != 0u && run != keep) {
            moy_play_end(run, MOY_PLAY_END_SERIAL);
        }
    }
}

typedef struct {
    mp_obj_base_t base;
    moy_tick_t t;
} tick_obj_t;

static const mp_obj_type_t tick_type;

static mp_obj_t tick_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw,
                              const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 0, false);
    tick_obj_t *o = mp_obj_malloc(tick_obj_t, type);
    memset(&o->t, 0, sizeof(o->t));
    moy_tick_start(&o->t, 30, true);
    o->t.rate = 0;
    o->t.period = 0;
    o->t.tick_ms = 0;
    return MP_OBJ_FROM_PTR(o);
}

static moy_tick_t *T(mp_obj_t self) {
    return &((tick_obj_t *)MP_OBJ_TO_PTR(self))->t;
}

// `rate` 60 opts in; anything else is the 30 the console guarantees.
static mp_obj_t tick_start(size_t n_args, const mp_obj_t *args) {
    moy_tick_start(T(args[0]), mp_obj_equal(args[1], MP_OBJ_NEW_SMALL_INT(60)) ? 60 : 30,
                   n_args > 2 ? mp_obj_is_true(args[2]) : true);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(tick_start_obj, 2, 3, tick_start);

static mp_obj_t tick_steady_mode(mp_obj_t self, mp_obj_t on) {
    moy_tick_mode(T(self), mp_obj_is_true(on), T(self)->uncapped);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(tick_steady_mode_obj, tick_steady_mode);

static mp_obj_t tick_uncap_mode(mp_obj_t self, mp_obj_t on) {
    moy_tick_mode(T(self), T(self)->steady, mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(tick_uncap_mode_obj, tick_uncap_mode);

static mp_obj_t tick_note_tick(mp_obj_t self, mp_obj_t s) {
    moy_tick_note(T(self), (moy_tick_real_t)mp_obj_get_float(s));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(tick_note_tick_obj, tick_note_tick);

static mp_obj_t tick_plan(mp_obj_t self, mp_obj_t dt) {
    return mp_obj_new_bool(moy_tick_plan(T(self), (moy_tick_real_t)mp_obj_get_float(dt), NULL));
}
static MP_DEFINE_CONST_FUN_OBJ_2(tick_plan_obj, tick_plan);

static mp_obj_t tick_cycle(mp_obj_t self, mp_obj_t div) {
    return mp_obj_new_float((mp_float_t)moy_tick_cycle(T(self), mp_obj_get_int(div)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(tick_cycle_obj, tick_cycle);

static mp_obj_t tick_fits(mp_obj_t self, mp_obj_t div) {
    return mp_obj_new_bool(moy_tick_fits(T(self), mp_obj_get_int(div)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(tick_fits_obj, tick_fits);

static void tick_attr(mp_obj_t self, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        return;                         // read-only
    }
    const moy_tick_t *t = T(self);
    switch (attr) {
        case MP_QSTR_rate: dest[0] = MP_OBJ_NEW_SMALL_INT(t->rate); return;
        case MP_QSTR_period: dest[0] = mp_obj_new_float((mp_float_t)t->period); return;
        case MP_QSTR_tick_ms: dest[0] = MP_OBJ_NEW_SMALL_INT(t->tick_ms); return;
        case MP_QSTR_steady: dest[0] = mp_obj_new_bool(t->steady); return;
        case MP_QSTR_uncapped: dest[0] = mp_obj_new_bool(t->uncapped); return;
        case MP_QSTR_div: dest[0] = MP_OBJ_NEW_SMALL_INT(t->div); return;
        case MP_QSTR_n: dest[0] = MP_OBJ_NEW_SMALL_INT(t->n); return;
        case MP_QSTR_draw: dest[0] = mp_obj_new_bool(t->draw); return;
        case MP_QSTR_ticks: dest[0] = mp_obj_new_int_from_uint(t->ticks); return;
        case MP_QSTR_draws: dest[0] = mp_obj_new_int_from_uint(t->draws); return;
        case MP_QSTR_misses: dest[0] = mp_obj_new_int_from_uint(t->misses); return;
        case MP_QSTR_tick_cost: dest[0] = mp_obj_new_float((mp_float_t)t->tick_cost); return;
        case MP_QSTR_draw_frame: dest[0] = mp_obj_new_float((mp_float_t)t->draw_frame); return;
        case MP_QSTR_tick_frame: dest[0] = mp_obj_new_float((mp_float_t)t->tick_frame); return;
        case MP_QSTR_late: dest[0] = mp_obj_new_float((mp_float_t)t->late); return;
        case MP_QSTR_probing: dest[0] = mp_obj_new_bool(t->probing); return;
        default:
            dest[1] = MP_OBJ_SENTINEL;  // the methods
            return;
    }
}

static const mp_rom_map_elem_t tick_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&tick_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_steady_mode), MP_ROM_PTR(&tick_steady_mode_obj) },
    { MP_ROM_QSTR(MP_QSTR_uncap_mode), MP_ROM_PTR(&tick_uncap_mode_obj) },
    { MP_ROM_QSTR(MP_QSTR_note_tick), MP_ROM_PTR(&tick_note_tick_obj) },
    { MP_ROM_QSTR(MP_QSTR_plan), MP_ROM_PTR(&tick_plan_obj) },
    { MP_ROM_QSTR(MP_QSTR_cycle), MP_ROM_PTR(&tick_cycle_obj) },
    { MP_ROM_QSTR(MP_QSTR_fits), MP_ROM_PTR(&tick_fits_obj) },
};
static MP_DEFINE_CONST_DICT(tick_locals, tick_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    tick_type, MP_QSTR_Tick, MP_TYPE_FLAG_NONE,
    make_new, tick_make_new,
    attr, tick_attr,
    locals_dict, &tick_locals
    );

// -- the runtime map's rows and the census ------------------------------------

static void rows_once(void) {
    static bool done;
    if (done) {
        return;
    }
    done = true;
    #ifdef MOY_WITH_LUA
    bool lua = true;
    #else
    bool lua = false;
    #endif
    #if defined(MOY_WASM) && MOY_WASM
    bool wasm = true;
    #else
    bool wasm = false;
    #endif
    moy_play_rows(lua, wasm, true);
}

typedef struct {
    const char *path;
    char *line;
} census_t;

static int census_one(void *ctx, const moy_cat_entry_t *e) {
    census_t *c = ctx;
    moy_play_census_line_at(c->path, e, c->line, 96);
    return 0;
}

static mp_obj_t mod_census(mp_obj_t path_obj) {
    char line[96] = "";
    rows_once();
    census_t c = { mp_obj_str_get_str(path_obj), line };
    if (moy_cat_entry(c.path, census_one, NULL, &c) != 0
        || line[0] == 0) {
        return mp_const_none;
    }
    char *a = strchr(line, ' ');
    char *b = a ? strchr(a + 1, ' ') : NULL;
    if (b == NULL) {
        return mp_const_none;
    }
    mp_obj_t t[3] = {
        mp_obj_new_str(line, (size_t)(a - line)),
        mp_obj_new_bool(strncmp(a + 1, "free", 4) == 0),
        mp_obj_new_str(b + 1, strlen(b + 1)),
    };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_census_obj, mod_census);

// -- the Player -----------------------------------------------------------------

// The objects a bound run reads from C: the input table and the tick model.
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_play_input_obj);
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_play_tick_obj);

extern moy_input_t *moy_input_table_of(mp_obj_t o);

static uint32_t run_arg(mp_obj_t o) {
    return (uint32_t)mp_obj_get_int_truncated(o);
}

static mp_obj_t raise_rc(int rc) {
    static const char *const WHAT[] = {
        "ok", "stale run", "full", "no memory", "no such cart", "runtime not in this image",
        "newer", "does not fit", "raised", "ended", "needs the VM",
    };
    mp_raise_msg_varg(&mp_type_RuntimeError, MP_ERROR_TEXT("moy_play: %s"),
                      rc >= 0 && rc <= MOY_PLAY_NEEDS_VM ? WHAT[rc] : "?");
}

// launch(path, paced[, flags]) -> the run's handle; RuntimeError when the
// cart will not read or its runtime is not in this image. `flags`: HOME,
// UNSIGNED (moy_play.h), which the stop verdict reads, and WASM or ELF, the
// module the console picked for a cart that names native chips (rule 1).
static mp_obj_t mod_launch(size_t n_args, const mp_obj_t *a) {
    rows_once();
    uint32_t run = 0;
    uint32_t flags = mp_obj_is_true(a[1]) ? MOY_PLAY_PACED : 0u;
    if (n_args > 2) {
        flags |= (uint32_t)mp_obj_get_int(a[2])
                 & (MOY_PLAY_HOME | MOY_PLAY_UNSIGNED | MOY_PLAY_WASM | MOY_PLAY_ELF);
    }
    const char *main = n_args > 3 && a[3] != mp_const_none ? mp_obj_str_get_str(a[3]) : NULL;
    int rc = moy_play_launch(mp_obj_str_get_str(a[0]), main, NULL, flags, &run);
    if (rc != MOY_PLAY_OK) {
        raise_rc(rc);
    }
    MP_STATE_VM(moy_play_input_obj) = MP_OBJ_NULL;
    MP_STATE_VM(moy_play_tick_obj) = MP_OBJ_NULL;
    return mp_obj_new_int_from_uint(run);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_launch_obj, 2, 4, mod_launch);

// bind(run, input, audio, tick) -- the run's input table (an InputTable or a
// HostInputTable), its audio session's handle (0: silent) and the Tick a
// paced run notes its costs into (None: not paced). TypeError for an input
// that is no table.
static mp_obj_t mod_bind(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    moy_input_t *in = moy_input_table_of(a[1]);
    if (in == NULL) {
        mp_raise_TypeError(MP_ERROR_TEXT("bind: not an input table"));
    }
    moy_tick_t *t = NULL;
    if (a[3] != mp_const_none) {
        if (!mp_obj_is_type(a[3], &tick_type)) {
            mp_raise_TypeError(MP_ERROR_TEXT("bind: not a Tick"));
        }
        t = T(a[3]);
    }
    int rc = moy_play_bind(run_arg(a[0]), in, (uint32_t)mp_obj_get_int_truncated(a[2]), t);
    if (rc != MOY_PLAY_OK) {
        raise_rc(rc);
    }
    MP_STATE_VM(moy_play_input_obj) = a[1];
    MP_STATE_VM(moy_play_tick_obj) = a[3] == mp_const_none ? MP_OBJ_NULL : a[3];
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_bind_obj, 4, 4, mod_bind);

// open(run) -- the row's check that its runtime is open; RuntimeError naming
// what it found otherwise.
static mp_obj_t mod_open(mp_obj_t run_obj) {
    uint32_t run = run_arg(run_obj);
    int rc = moy_play_open(run);
    if (rc == MOY_PLAY_RAISED) {
        moy_play_info_t info;
        moy_play_info(run, &info);
        mp_raise_msg_varg(&mp_type_RuntimeError, MP_ERROR_TEXT("%s"), info.error);
    }
    if (rc != MOY_PLAY_OK) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_open_obj, mod_open);

// frame(run, ticks, dt, render, x, y, touch[, face[, room[, rows, n]]]) -> QUIT | VIEW bits.
// With no ticks it only takes the pointer, whose press edge then waits for
// the next tick (a paced run's frame that runs none).
// The pointer is the console's, in the cart's coordinates; `face`, how the
// run's ui frame draws (moy_play_in_t's); `room`, an app's ui frame (x, y, w,
// h: its content_rect()), None for a game's whole canvas; `rows`, the
// frame's contacts besides the pointer in the cart's canvas, [x, y, id, flags]
// each, `n` of them (moy_play_contacts). A cart that raised
// raises RuntimeError with its own text, which is how the Player has always
// captured a Lua cart's crash.
static mp_obj_t mod_frame(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    uint32_t run = run_arg(a[0]);
    moy_play_in_t in = {
        (int32_t)mp_obj_get_int(a[4]), (int32_t)mp_obj_get_int(a[5]),
        (int32_t)mp_obj_get_int(a[6]), n_args > 7 ? (int32_t)mp_obj_get_int(a[7]) : 0, {0},
    };
    if (n_args > 8 && a[8] != mp_const_none) {
        mp_obj_t *v;
        mp_obj_get_array_fixed_n(a[8], 4, &v);
        for (int i = 0; i < 4; i++) {
            in.room[i] = (int32_t)mp_obj_get_int(v[i]);
        }
    }
    moy_play_input(run, &in);
    if (n_args > 10) {
        size_t cap;
        mp_obj_t *rows;
        mp_obj_get_array(a[9], &cap, &rows);
        mp_int_t nc = mp_obj_get_int(a[10]);
        if (nc < 0 || (size_t)nc > cap || nc > (mp_int_t)MOY_INPUT_CONTACTS) {
            mp_raise_ValueError(MP_ERROR_TEXT("frame: n"));
        }
        moy_input_contact_t c[MOY_INPUT_CONTACTS];
        for (mp_int_t i = 0; i < nc; i++) {
            size_t k;
            mp_obj_t *row;
            mp_obj_get_array(rows[i], &k, &row);
            if (k < 4) {
                mp_raise_ValueError(MP_ERROR_TEXT("frame: a row of four"));
            }
            c[i].x = (int32_t)mp_obj_get_int(row[0]);
            c[i].y = (int32_t)mp_obj_get_int(row[1]);
            c[i].id = (uint32_t)mp_obj_get_int_truncated(row[2]);
            c[i].flags = (uint8_t)mp_obj_get_int(row[3]);
        }
        moy_play_contacts(run, c, (uint8_t)nc);
    }
    uint32_t out = 0;
    if (mp_obj_get_int(a[1]) <= 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    mp_int_t n = mp_obj_get_int(a[1]);
    int rc = moy_play_frame(run, (uint8_t)(n < 0 ? 0 : n > 255 ? 255 : n),
                            (float)mp_obj_get_float(a[2]), mp_obj_is_true(a[3]), &out);
    if (rc == MOY_PLAY_RAISED) {
        moy_play_info_t info;
        moy_play_info(run, &info);
        mp_raise_msg_varg(&mp_type_RuntimeError, MP_ERROR_TEXT("%s"), info.error);
    }
    if (rc != MOY_PLAY_OK) {
        raise_rc(rc);
    }
    return MP_OBJ_NEW_SMALL_INT(out);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_frame_obj, 7, 11, mod_frame);

// end(run[, why]) -- the run's books closed; a stale handle is a no-op.
static mp_obj_t mod_end(size_t n_args, const mp_obj_t *a) {
    moy_play_end(run_arg(a[0]), n_args > 1 ? mp_obj_get_int(a[1]) : MOY_PLAY_END_QUIT);
    MP_STATE_VM(moy_play_input_obj) = MP_OBJ_NULL;
    MP_STATE_VM(moy_play_tick_obj) = MP_OBJ_NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_end_obj, 1, 2, mod_end);

// hold(run, ms) -- a pause of `ms` the run's clock skips; a stale handle is a no-op.
static mp_obj_t mod_hold(mp_obj_t run, mp_obj_t ms) {
    moy_play_hold(run_arg(run), (uint32_t)mp_obj_get_int(ms));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_hold_obj, mod_hold);

static mp_obj_t stack_obj(uint32_t v) {
    return v == MOY_PLAY_NO_STACK ? mp_const_none : mp_obj_new_int_from_uint(v);
}

// info([run]) -> (runtime, vm_free, why, frames, ticks, upcalls, ended,
// error, stack_open, stack_frame, end_why, stop, vm_down, fit, stuck, say), the live run's
// or the last one's (`stop`: the launch's stop verdict, "stops" or the clause
// that kept the VM; `vm_down`: it ran with the VM stopped; `fit`: the
// verdict's fit check with the VM up -- (need, need_block, free, largest,
// freed) bytes, `freed` what the stop would give back -- or None when it did not reach one; `stuck`: the runaway
// watch ended a tick; `say`: the panel words a stopped run failed under,
// moy_play_fail's, -1 its error's own); None when
// there is none. `upcalls` is a tuple by class: CONSOLE, APP, DRIVER,
// SERVICE, REFUSED; the two stack readings are moy_play.stack()'s, taken
// after the open and as of the last frame that read it (moy_play.h), None off a board.
static mp_obj_t mod_info(size_t n_args, const mp_obj_t *a) {
    uint32_t run = n_args > 0 ? run_arg(a[0]) : moy_play_last();
    moy_play_info_t i;
    if (moy_play_info(run, &i) != MOY_PLAY_OK) {
        return mp_const_none;
    }
    mp_obj_t up[MOY_PLAY_UPC];
    for (int k = 0; k < MOY_PLAY_UPC; k++) {
        up[k] = mp_obj_new_int_from_uint(i.upcalls[k]);
    }
    const char *why = moy_play_why_name(i.why);
    const char *stop = moy_play_stop_name(i.stop_why);
    mp_obj_t fit = mp_const_none;
    if (i.fit[0] != 0u) {
        mp_obj_t f[5];
        for (int k = 0; k < 5; k++) {
            f[k] = mp_obj_new_int_from_uint(i.fit[k]);
        }
        fit = mp_obj_new_tuple(5, f);
    }
    mp_obj_t t[16] = {
        mp_obj_new_str(i.runtime, strlen(i.runtime)),
        mp_obj_new_bool(i.vm_free),
        mp_obj_new_str(why, strlen(why)),
        mp_obj_new_int_from_uint(i.frames),
        mp_obj_new_int_from_uint(i.ticks),
        mp_obj_new_tuple(MOY_PLAY_UPC, up),
        mp_obj_new_bool(i.ended),
        i.raised ? mp_obj_new_str(i.error, strlen(i.error)) : mp_const_none,
        stack_obj(i.stack_open),
        stack_obj(i.stack_frame),
        MP_OBJ_NEW_SMALL_INT(i.end_why),
        mp_obj_new_str(stop, strlen(stop)),
        mp_obj_new_bool(i.vm_down),
        fit,
        mp_obj_new_bool(i.stuck),
        MP_OBJ_NEW_SMALL_INT(i.say),
    };
    return mp_obj_new_tuple(16, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_info_obj, 0, 1, mod_info);

// stack() -> the calling task's stack high-water mark in bytes (the least
// it has had free since it started), or None off a board.
static mp_obj_t mod_stack(void) {
    return stack_obj(moy_play_stack_free());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_stack_obj, mod_stack);

static mp_obj_t mod_watch(mp_obj_t ms) {
    moy_play_watch_budget((uint32_t)mp_obj_get_int(ms));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_watch_obj, mod_watch);

// What a Python run is stopped with (moy_play.h, A PYTHON RUN IS A GUEST): no
// Exception, so that a cart's own handlers let it by.
static MP_DEFINE_CONST_OBJ_TYPE(
    stuck_type, MP_QSTR_Stuck, MP_TYPE_FLAG_NONE,
    make_new, mp_obj_exception_make_new,
    print, mp_obj_exception_print,
    attr, mp_obj_exception_attr,
    parent, &mp_type_BaseException);

#if MICROPY_ENABLE_VM_ABORT
// One object a VM, which allocates nothing where the VM may have no room.
MP_REGISTER_ROOT_POINTER(mp_obj_exception_t moy_play_stuck);
#define STUCK MP_OBJ_FROM_PTR(&MP_STATE_VM(moy_play_stuck))

// Cleared, a native loop's next turn takes what is pending
// (tools/patch_native_lines.py).
extern volatile uintptr_t mp_native_go;
#pragma weak mp_native_go
// The VM's thread is in a socket's wait or a lookup (tools/patch_socket_wait.py).
extern volatile uint8_t moy_socket_waits;
#pragma weak moy_socket_waits

static volatile bool s_guest_net;       // the budget ran out in one

static void native_go(uintptr_t on) {
    if (&mp_native_go != NULL) {
        mp_native_go = on;
    }
}

// The watcher's task: only what is safe beside a running VM, as Ctrl-C does.
static bool guest_stop(int stage) {
    if (stage == 0) {
        return MP_STATE_MAIN_THREAD(mp_pending_exception) == STUCK;
    }
    if (stage == 1) {
        s_guest_net = &moy_socket_waits != NULL && moy_socket_waits != 0u;
        mp_obj_exception_t *e = MP_OBJ_TO_PTR(STUCK);
        e->base.type = &stuck_type;
        e->traceback_data = NULL;
        e->args = (mp_obj_tuple_t *)&mp_const_empty_tuple_obj;
        mp_sched_exception(STUCK);
    } else {
        mp_sched_vm_abort();
    }
    native_go(0);
    return true;
}

static void guest_end(nlr_buf_t *outer) {
    if (moy_play_watch_guest_end() != 0) {
        if (MP_STATE_MAIN_THREAD(mp_pending_exception) == STUCK) {
            MP_STATE_MAIN_THREAD(mp_pending_exception) = MP_OBJ_NULL;
        }
        MP_STATE_VM(vm_abort) = false;
        native_go(1);
    }
    nlr_set_abort(outer);
}
#endif

// guest(pid, rate, fn, *args) -> fn(*args) as one tick of Python run `pid`,
// which the crash record names, under the runaway watch: `rate` its frames a
// second (0: unpaced), or -1 its start. Raises Stuck where the watch ended it.
// Off the main thread, inside a tick already watched, and in a VM with no
// abort (the browser's), a plain call.
static mp_obj_t mod_guest(size_t n_args, const mp_obj_t *a) {
    moy_play_ticking((uint32_t)mp_obj_get_int(a[0]));
    int rate = mp_obj_get_int(a[1]);
    #if MICROPY_ENABLE_VM_ABORT
    uint32_t budget = mp_thread_is_main_thread() ? moy_play_watch_guest(rate, guest_stop) : 0u;
    if (budget != 0u) {
        nlr_buf_t *outer = nlr_get_abort();
        mp_obj_dict_t *globals = mp_globals_get();
        mp_obj_dict_t *locals = mp_locals_get();
        uint16_t gc_depth = MP_STATE_THREAD(gc_lock_depth);
        bool sched_unlocked = MP_STATE_VM(sched_state) >= 0;
        nlr_buf_t nlr;
        if (nlr_push(&nlr) == 0) {
            nlr_set_abort(&nlr);
            mp_obj_t r = mp_call_function_n_kw(a[2], n_args - 3, 0, a + 3);
            guest_end(outer);
            nlr_pop();
            return r;
        }
        guest_end(outer);
        if (nlr.ret_val != NULL && nlr.ret_val != MP_OBJ_TO_PTR(STUCK)) {
            nlr_jump(nlr.ret_val);
        }
        if (nlr.ret_val == NULL) {
            // The abort, past every handler: what they would have put back
            // (modmoy_guard.c).
            mp_globals_set(globals);
            mp_locals_set(locals);
            MP_STATE_THREAD(gc_lock_depth) = gc_depth;
            while (sched_unlocked && MP_STATE_VM(sched_state) < 0) {
                mp_sched_unlock();
            }
        }
        char say[128];
        int n = s_guest_net ? moy_chrome_stuck_net(say, sizeof(say), budget)
                            : moy_chrome_stuck_text(say, sizeof(say), budget);
        mp_obj_t text = mp_obj_new_str(say, (size_t)n < sizeof(say) ? (size_t)n : sizeof(say) - 1u);
        MP_STATE_VM(moy_play_stuck).args = MP_OBJ_TO_PTR(mp_obj_new_tuple(1, &text));
        nlr_jump(MP_OBJ_TO_PTR(STUCK));
    }
    #endif
    (void)rate;
    return mp_call_function_n_kw(a[2], n_args - 3, 0, a + 3);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR(mod_guest_obj, 3, mod_guest);

// lockstep(run) -> 1 the frame simulates, 0 it stalls or waits, None: no
// match (moy_play_lockstep).
static mp_obj_t mod_lockstep(mp_obj_t run_obj) {
    uint8_t ticks = 0;
    if (!moy_play_lockstep(run_arg(run_obj), (uint32_t)mp_hal_ticks_ms(), &ticks)) {
        return mp_const_none;
    }
    return MP_OBJ_NEW_SMALL_INT(ticks);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_lockstep_obj, mod_lockstep);

// program(run, pid, words, wire, pmem) -> True when the run is native game
// `pid`'s (moy_play_program): `words` an array('i') of its frame words, `wire`
// the console's 64 wire colours, `pmem` its pmem.bin or None.
static mp_obj_t mod_program(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t w, p;
    const int32_t *in = NULL;
    int n = 0;
    if (a[2] != mp_const_none) {
        mp_get_buffer_raise(a[2], &w, MP_BUFFER_READ);
        in = (const int32_t *)w.buf;
        n = (int)(w.len / sizeof(int32_t));
    }
    mp_get_buffer_raise(a[3], &p, MP_BUFFER_READ);
    if (p.len < 128u) {
        mp_raise_ValueError(MP_ERROR_TEXT("program: 64 colours"));
    }
    const char *pm = a[4] == mp_const_none ? NULL : mp_obj_str_get_str(a[4]);
    return mp_obj_new_bool(moy_play_program(run_arg(a[0]), (uint32_t)mp_obj_get_int(a[1]), in, n,
                                            (const uint16_t *)p.buf, pm) == MOY_PLAY_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_program_obj, 5, 5, mod_program);

// front(run) -> True when the run took the loop's foreground (moy_play_front).
static mp_obj_t mod_front(mp_obj_t run_obj) {
    return mp_obj_new_bool(moy_play_front(run_arg(run_obj)) == MOY_PLAY_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_front_obj, mod_front);

static mp_obj_t mod_front_live(void) {
    return mp_obj_new_bool(moy_play_front_live());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_front_live_obj, mod_front_live);

// front_back() -> True when a run is in front: its next frame is the console's.
static mp_obj_t mod_front_back(void) {
    return mp_obj_new_bool(moy_play_front_back());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_front_back_obj, mod_front_back);

static mp_obj_t mod_current(void) {
    return mp_obj_new_int_from_uint(moy_play_current());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_current_obj, mod_current);

// cart_start(bit) -- the input table's bit a cart's start reads, -1 none.
static mp_obj_t mod_cart_start(mp_obj_t bit) {
    moy_play_cart_start(mp_obj_get_int(bit));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_cart_start_obj, mod_cart_start);

// pmem_off(run) -- a run whose cart was deleted saves its pmem nowhere.
static mp_obj_t mod_pmem_off(mp_obj_t run_obj) {
    int rc = moy_play_pmem_off(run_arg(run_obj));
    if (rc != MOY_PLAY_OK) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_pmem_off_obj, mod_pmem_off);

// mute(run, on) -- a run held aside reads no input.
static mp_obj_t mod_mute(mp_obj_t run_obj, mp_obj_t on) {
    int rc = moy_play_mute(run_arg(run_obj), mp_obj_is_true(on));
    if (rc != MOY_PLAY_OK) {
        raise_rc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_mute_obj, mod_mute);

// proc_row(run) -- the run's process row (moy_proc.h): (pid, tier, kind,
// state, bound, grant), or None for a VM run or a stale handle. Not `proc`:
// the frozen console uses that name, and a qstr both pools carry collides
// (native/moy_web/modmoy_web.c's `assets()` has the story).
static mp_obj_t mod_proc(mp_obj_t run_obj) {
    moy_proc_row_t *p;
    if (moy_proc_get(moy_play_proc(run_arg(run_obj)), &p) != MOY_PROC_OK) {
        return mp_const_none;
    }
    mp_obj_t t[6] = {
        mp_obj_new_int_from_uint(p->pid), MP_OBJ_NEW_SMALL_INT(p->tier),
        MP_OBJ_NEW_SMALL_INT(p->kind), MP_OBJ_NEW_SMALL_INT(p->state),
        mp_obj_new_bool(p->engine != NULL), mp_obj_new_int_from_uint(moy_proc_grant(p)),
    };
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_proc_obj, mod_proc);

static mp_obj_t mod_runs(void) {
    return MP_OBJ_NEW_SMALL_INT(moy_play_runs());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_runs_obj, mod_runs);

// THE SHARES' ROWS (moy_play.h).
static mp_obj_t share_obj(uint32_t v) {
    return v >= MOY_SHARE_NONE ? mp_const_none : mp_obj_new_int_from_uint(v);
}

static mp_obj_t mod_shares(size_t n_args, const mp_obj_t *args) {
    const char *board = n_args > 0 && args[0] != mp_const_none ? mp_obj_str_get_str(args[0]) : NULL;
    if (moy_share_row(board, MOY_SHARE_PROCS) == MOY_SHARE_NONE) {
        return mp_const_none;
    }
    mp_obj_t rows[MOY_SHARE_ROWS];
    for (uint8_t r = 0; r < MOY_SHARE_ROWS; r++) {
        rows[r] = share_obj(moy_share_row(board, r));
    }
    return mp_obj_new_tuple(MOY_SHARE_ROWS, rows);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_shares_obj, 0, 1, mod_shares);

static mp_obj_t mod_share_held(mp_obj_t row) {
    return mp_obj_new_int_from_uint(moy_share_held((uint8_t)mp_obj_get_int(row)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_share_held_obj, mod_share_held);

// THE SRAM BUDGET (moy_play.h).
static mp_obj_t mod_sram(size_t n_args, const mp_obj_t *args) {
    const char *board = n_args > 0 && args[0] != mp_const_none ? mp_obj_str_get_str(args[0]) : NULL;
    uint32_t floor = moy_sram_floor(board);
    if (floor == MOY_SHARE_NONE) {
        return mp_const_none;
    }
    mp_obj_t rows[1 + MOY_SRAM_ROWS];
    rows[0] = mp_obj_new_int_from_uint(floor);
    for (uint8_t r = 0; r < MOY_SRAM_ROWS; r++) {
        rows[1 + r] = share_obj(moy_sram_row(board, r));
    }
    return mp_obj_new_tuple(1 + MOY_SRAM_ROWS, rows);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_sram_obj, 0, 1, mod_sram);

static mp_obj_t mod_sram_fit(size_t n_args, const mp_obj_t *args) {
    uint32_t free_ = n_args > 1 ? (uint32_t)mp_obj_get_int(args[1]) : moy_sram_free();
    return mp_obj_new_bool(moy_sram_fit((uint8_t)mp_obj_get_int(args[0]), free_) == MOY_PLAY_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_sram_fit_obj, 1, 2, mod_sram_fit);

static mp_obj_t mod_sram_hold(mp_obj_t n) {
    return mp_obj_new_int_from_uint(moy_sram_hold((uint32_t)mp_obj_get_int(n)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_sram_hold_obj, mod_sram_hold);

#pragma weak moy_play_stop_gives
// stop_gives() -> what a stop gives a compiled cart back, 0 on a board
// without the stop (moy_play_stop.c).
// THE RUNNING SET (moy_play.h): begin(name[, at]) -> pid, detach(pid),
// promote(pid), close(pid[, why]), serve(pid) -> the one served before,
// front_pid(), spine() -> ((pid, place), ...) oldest first, spine_reset().
static mp_obj_t mod_begin(size_t n_args, const mp_obj_t *args) {
    uint32_t pid = 0;
    moy_play_begin(mp_obj_str_get_str(args[0]),
                   n_args > 1 ? (uint8_t)mp_obj_get_int(args[1]) : MOY_PLAY_AT_FRONT, &pid);
    return mp_obj_new_int_from_uint(pid);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_begin_obj, 1, 2, mod_begin);

static mp_obj_t mod_detach(mp_obj_t pid) {
    return mp_obj_new_bool(moy_play_detach((uint32_t)mp_obj_get_int(pid)) == MOY_PLAY_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_detach_obj, mod_detach);

static mp_obj_t mod_promote(mp_obj_t pid) {
    return mp_obj_new_bool(moy_play_promote((uint32_t)mp_obj_get_int(pid)) == MOY_PLAY_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_promote_obj, mod_promote);

static mp_obj_t mod_close(size_t n_args, const mp_obj_t *args) {
    const char *why = n_args > 1 ? mp_obj_str_get_str(args[1]) : "exit";
    return mp_obj_new_bool(moy_play_close((uint32_t)mp_obj_get_int(args[0]), why)
                           == MOY_PLAY_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_close_obj, 1, 2, mod_close);

static mp_obj_t mod_serve(mp_obj_t pid) {
    return mp_obj_new_int_from_uint(moy_play_serve((uint32_t)mp_obj_get_int(pid)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_serve_obj, mod_serve);

static mp_obj_t mod_front_pid(void) {
    return mp_obj_new_int_from_uint(moy_play_front_pid());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_front_pid_obj, mod_front_pid);

static mp_obj_t mod_spine(void) {
    uint32_t pid;
    uint8_t at;
    uint32_t n = 0;
    while (moy_play_set_at(n, &pid, &at)) {
        n++;
    }
    mp_obj_tuple_t *t = MP_OBJ_TO_PTR(mp_obj_new_tuple(n, NULL));
    for (uint32_t i = 0; i < n && moy_play_set_at(i, &pid, &at); i++) {
        mp_obj_t row[2] = { mp_obj_new_int_from_uint(pid), MP_OBJ_NEW_SMALL_INT(at) };
        t->items[i] = mp_obj_new_tuple(2, row);
    }
    return MP_OBJ_FROM_PTR(t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_spine_obj, mod_spine);

static mp_obj_t mod_spine_reset(void) {
    moy_play_set_reset();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_spine_reset_obj, mod_spine_reset);

static mp_obj_t mod_stop_gives(void) {
    return mp_obj_new_int_from_ull(moy_play_stop_gives != NULL ? moy_play_stop_gives() : 0u);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_stop_gives_obj, mod_stop_gives);

// stop_again(run) -> the stop verdict asked again for a run whose load found
// no room ("stops" or "media" where the stop makes it), its own word otherwise.
static mp_obj_t mod_stop_again(mp_obj_t run_in) {
    uint8_t why;
    int rc = moy_play_stop_again(run_arg(run_in), &why);
    if (rc != MOY_PLAY_OK) {
        raise_rc(rc);
    }
    const char *w = moy_play_stop_name(why);
    return mp_obj_new_str(w, strlen(w));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_stop_again_obj, mod_stop_again);

static mp_obj_t mod_kill_below(mp_obj_t procs_held) {
    return share_obj(moy_share_kill_below((uint32_t)mp_obj_get_int(procs_held)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_kill_below_obj, mod_kill_below);

static mp_obj_t mod_module(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    size_t mn = 0;
    const char *main = a[1] == mp_const_none ? NULL : mp_obj_str_get_data(a[1], &mn);
    moy_play_module_t m;
    if (!moy_play_cart_module(mp_obj_str_get_str(a[0]), main, mn,
                         a[2] == mp_const_none ? NULL : mp_obj_str_get_str(a[2]),
                         a[3] == mp_const_none ? NULL : mp_obj_str_get_str(a[3]), &m)) {
        return mp_const_none;
    }
    mp_obj_t t[3] = {
        mp_obj_new_str(m.module, strlen(m.module)), mp_obj_new_bool(m.interp),
        mp_obj_new_int_from_uint(m.size),
    };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_module_obj, 4, 4, mod_module);

// direct(path) -> whether the main.wasm at `path` can leave a direct-colour
// frame (moy_play_direct).
static mp_obj_t mod_direct(mp_obj_t path) {
    return mp_obj_new_bool(moy_play_direct(mp_obj_str_get_str(path)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_direct_obj, mod_direct);

static mp_obj_t mod_wasm_head(mp_obj_t path) {
    uint8_t *head = NULL;
    size_t n = 0;
    int e = moy_play_head(mp_obj_str_get_str(path), &head, &n);
    if (e != 0) {
        mp_raise_OSError(e);
    }
    mp_obj_t out = mp_obj_new_bytes(head, n);
    moy_kfree(head);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_wasm_head_obj, mod_wasm_head);

static mp_obj_t mod_sha(mp_obj_t path) {
    char hex[65];
    int e = moy_play_sha(mp_obj_str_get_str(path), hex);
    if (e != 0) {
        mp_raise_OSError(e);
    }
    return mp_obj_new_str(hex, 64);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_sha_obj, mod_sha);

// moy_play_retry's verdict as the console reads it: None, or why the cart is
// on the interpreter (moycore's wasm_interp() answers the same words).
mp_obj_t moy_play_interp_obj(int why) {
    switch (why) {
    case MOY_PLAY_INTERP_MISSING: return MP_OBJ_NEW_QSTR(MP_QSTR_missing);
    case MOY_PLAY_INTERP_UNSIGNED: return MP_OBJ_NEW_QSTR(MP_QSTR_unsigned);
    case MOY_PLAY_INTERP_FIRMWARE: return MP_OBJ_NEW_QSTR(MP_QSTR_firmware);
    default: return mp_const_none;
    }
}

static mp_obj_t mod_retry(mp_obj_t err) {
    return moy_play_interp_obj(moy_play_retry(mp_obj_str_get_str(err)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_retry_obj, mod_retry);

// The radio link and its lockstep session (modmoy_match.c).
extern const mp_obj_type_t moy_play_match_type;
extern const mp_obj_fun_builtin_fixed_t moy_play_seed_of_obj;
// The chrome (modmoy_chrome.c).
extern const mp_obj_fun_builtin_fixed_t moy_chrome_inks_obj,
    moy_chrome_band_obj, moy_chrome_note_pressed_obj, moy_chrome_ms_obj,
    moy_chrome_say_title_obj, moy_chrome_crash_title_obj, moy_chrome_newer_text_obj;
extern const mp_obj_fun_builtin_var_t moy_chrome_panel_obj,
    moy_chrome_cell_obj, moy_chrome_toast_arm_obj, moy_chrome_note_obj,
    moy_chrome_notice_obj, moy_chrome_fit_text_obj;

static const mp_rom_map_elem_t moy_play_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_play) },
    { MP_ROM_QSTR(MP_QSTR_Tick), MP_ROM_PTR(&tick_type) },
    { MP_ROM_QSTR(MP_QSTR_census), MP_ROM_PTR(&mod_census_obj) },
    { MP_ROM_QSTR(MP_QSTR_launch), MP_ROM_PTR(&mod_launch_obj) },
    { MP_ROM_QSTR(MP_QSTR_bind), MP_ROM_PTR(&mod_bind_obj) },
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&mod_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&mod_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_end), MP_ROM_PTR(&mod_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_hold), MP_ROM_PTR(&mod_hold_obj) },
    { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&mod_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_current), MP_ROM_PTR(&mod_current_obj) },
    { MP_ROM_QSTR(MP_QSTR_runs), MP_ROM_PTR(&mod_runs_obj) },
    { MP_ROM_QSTR(MP_QSTR_mute), MP_ROM_PTR(&mod_mute_obj) },
    { MP_ROM_QSTR(MP_QSTR_pmem_off), MP_ROM_PTR(&mod_pmem_off_obj) },
    { MP_ROM_QSTR(MP_QSTR_cart_start), MP_ROM_PTR(&mod_cart_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_proc_row), MP_ROM_PTR(&mod_proc_obj) },
    { MP_ROM_QSTR(MP_QSTR_lockstep), MP_ROM_PTR(&mod_lockstep_obj) },
    { MP_ROM_QSTR(MP_QSTR_front), MP_ROM_PTR(&mod_front_obj) },
    { MP_ROM_QSTR(MP_QSTR_program), MP_ROM_PTR(&mod_program_obj) },
    { MP_ROM_QSTR(MP_QSTR_front_live), MP_ROM_PTR(&mod_front_live_obj) },
    { MP_ROM_QSTR(MP_QSTR_front_back), MP_ROM_PTR(&mod_front_back_obj) },
    { MP_ROM_QSTR(MP_QSTR_begin), MP_ROM_PTR(&mod_begin_obj) },
    { MP_ROM_QSTR(MP_QSTR_detach), MP_ROM_PTR(&mod_detach_obj) },
    { MP_ROM_QSTR(MP_QSTR_promote), MP_ROM_PTR(&mod_promote_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&mod_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_serve), MP_ROM_PTR(&mod_serve_obj) },
    { MP_ROM_QSTR(MP_QSTR_front_pid), MP_ROM_PTR(&mod_front_pid_obj) },
    { MP_ROM_QSTR(MP_QSTR_spine), MP_ROM_PTR(&mod_spine_obj) },
    { MP_ROM_QSTR(MP_QSTR_spine_reset), MP_ROM_PTR(&mod_spine_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_module), MP_ROM_PTR(&mod_module_obj) },
    { MP_ROM_QSTR(MP_QSTR_wasm_head), MP_ROM_PTR(&mod_wasm_head_obj) },
    { MP_ROM_QSTR(MP_QSTR_direct), MP_ROM_PTR(&mod_direct_obj) },
    { MP_ROM_QSTR(MP_QSTR_sha), MP_ROM_PTR(&mod_sha_obj) },
    { MP_ROM_QSTR(MP_QSTR_retry), MP_ROM_PTR(&mod_retry_obj) },
    { MP_ROM_QSTR(MP_QSTR_AT_FRONT), MP_ROM_INT(MOY_PLAY_AT_FRONT) },
    { MP_ROM_QSTR(MP_QSTR_AT_BACK), MP_ROM_INT(MOY_PLAY_AT_BACK) },
    { MP_ROM_QSTR(MP_QSTR_AT_OWN), MP_ROM_INT(MOY_PLAY_AT_OWN) },
    { MP_ROM_QSTR(MP_QSTR_shares), MP_ROM_PTR(&mod_shares_obj) },
    { MP_ROM_QSTR(MP_QSTR_share_held), MP_ROM_PTR(&mod_share_held_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram), MP_ROM_PTR(&mod_sram_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram_fit), MP_ROM_PTR(&mod_sram_fit_obj) },
    { MP_ROM_QSTR(MP_QSTR_sram_hold), MP_ROM_PTR(&mod_sram_hold_obj) },
    { MP_ROM_QSTR(MP_QSTR_SRAM_RADIO), MP_ROM_INT(MOY_SRAM_RADIO) },
    { MP_ROM_QSTR(MP_QSTR_SRAM_AUDIO), MP_ROM_INT(MOY_SRAM_AUDIO) },
    { MP_ROM_QSTR(MP_QSTR_SRAM_BLE), MP_ROM_INT(MOY_SRAM_BLE) },
    { MP_ROM_QSTR(MP_QSTR_SRAM_SVCS), MP_ROM_INT(MOY_SRAM_SVCS) },
    { MP_ROM_QSTR(MP_QSTR_kill_below), MP_ROM_PTR(&mod_kill_below_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop_gives), MP_ROM_PTR(&mod_stop_gives_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop_again), MP_ROM_PTR(&mod_stop_again_obj) },
    { MP_ROM_QSTR(MP_QSTR_END_MENU), MP_ROM_INT(MOY_PLAY_END_MENU) },
    { MP_ROM_QSTR(MP_QSTR_END_LINK), MP_ROM_INT(MOY_PLAY_END_LINK) },
    { MP_ROM_QSTR(MP_QSTR_END_SERIAL), MP_ROM_INT(MOY_PLAY_END_SERIAL) },
    { MP_ROM_QSTR(MP_QSTR_stack), MP_ROM_PTR(&mod_stack_obj) },
    { MP_ROM_QSTR(MP_QSTR_watch), MP_ROM_PTR(&mod_watch_obj) },
    { MP_ROM_QSTR(MP_QSTR_guest), MP_ROM_PTR(&mod_guest_obj) },
    { MP_ROM_QSTR(MP_QSTR_Stuck), MP_ROM_PTR(&stuck_type) },
    { MP_ROM_QSTR(MP_QSTR_QUIT), MP_ROM_INT(MOY_PLAY_QUIT) },
    { MP_ROM_QSTR(MP_QSTR_HOME), MP_ROM_INT(MOY_PLAY_HOME) },
    { MP_ROM_QSTR(MP_QSTR_UNSIGNED), MP_ROM_INT(MOY_PLAY_UNSIGNED) },
    { MP_ROM_QSTR(MP_QSTR_WASM), MP_ROM_INT(MOY_PLAY_WASM) },
    { MP_ROM_QSTR(MP_QSTR_ELF), MP_ROM_INT(MOY_PLAY_ELF) },
    { MP_ROM_QSTR(MP_QSTR_VIEW), MP_ROM_INT(MOY_PLAY_VIEW) },
    { MP_ROM_QSTR(MP_QSTR_END_QUIT), MP_ROM_INT(MOY_PLAY_END_QUIT) },
    { MP_ROM_QSTR(MP_QSTR_END_CRASH), MP_ROM_INT(MOY_PLAY_END_CRASH) },
    { MP_ROM_QSTR(MP_QSTR_MAX_CATCHUP), MP_ROM_INT(MOY_TICK_MAX_CATCHUP) },
    { MP_ROM_QSTR(MP_QSTR_MAX_DIV), MP_ROM_INT(MOY_TICK_MAX_DIV) },
    { MP_ROM_QSTR(MP_QSTR_Match), MP_ROM_PTR(&moy_play_match_type) },
    { MP_ROM_QSTR(MP_QSTR_seed_of), MP_ROM_PTR(&moy_play_seed_of_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_inks), MP_ROM_PTR(&moy_chrome_inks_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_panel), MP_ROM_PTR(&moy_chrome_panel_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_say_title), MP_ROM_PTR(&moy_chrome_say_title_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_crash_title), MP_ROM_PTR(&moy_chrome_crash_title_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_fit_text), MP_ROM_PTR(&moy_chrome_fit_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_newer_text), MP_ROM_PTR(&moy_chrome_newer_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_strip_band), MP_ROM_PTR(&moy_chrome_band_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_strip_cell), MP_ROM_PTR(&moy_chrome_cell_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_notice), MP_ROM_PTR(&moy_chrome_notice_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_toast_arm), MP_ROM_PTR(&moy_chrome_toast_arm_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_note), MP_ROM_PTR(&moy_chrome_note_obj) },
    { MP_ROM_QSTR(MP_QSTR_chrome_note_pressed), MP_ROM_PTR(&moy_chrome_note_pressed_obj) },
    { MP_ROM_QSTR(MP_QSTR_kernel_ms), MP_ROM_PTR(&moy_chrome_ms_obj) },
};
static MP_DEFINE_CONST_DICT(moy_play_globals, moy_play_globals_table);

const mp_obj_module_t moy_play_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_play_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_play, moy_play_module);
