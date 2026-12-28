// moy_input's MicroPython binding: the input table (moy_input.h) as the module
// `moy_input`, its names those face.json lists: the rows here are the hand
// ones, the rest are generated into modmoy_input_face.h.
//
//   NAMES, HOST_NAMES             the buttons, libmoy's order then the console's
//   InputTable(), HostInputTable() a table over all fifteen names, or the host's
//                                 eight; kernel() is the drivers' table
//   InputSource                   table.source(name, player=0): one producer
//   Pointer(w, h, idle_ms=...)    a screen-space cursor
//   pointer_state(inp, out)       the pointer a cart sees: [x, y, P_*, 0]
//   table.reader(kinds)/events(into, r)/pending(r)   the event rings' readers;
//                                 source.set_events/post/ring a source's ring
//
// A table carries a dict for the attributes the shell hangs on its input
// (game_pointer, netplay_live, players, ...). Nothing a frame calls allocates:
// the reads answer small ints and bools, button_masks fills a caller's list.

#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/objlist.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/smallint.h"

#include "moy_ble.h"
#include "moy_drivers.h"
#include "moy_edge.h"
#include "moy_hid.h"
#include "moy_input.h"
#include "moy_tpad.h"

#include "modmoy_input_face.h"

// The board's drivers: keyboard(), touch(), trackball() and ble(), and the
// frame's stage over them. A build that has none -- the browser's, whose input
// is the page's events posted into sources -- sets MOY_INPUT_DRIVERS=0 and
// builds none of their C (micropython.mk): the four names are absent, so
// `hasattr(moy_input, "ble")` is the probe. kick() and task_stack_free() stay,
// answered by moy_input_task.c's driverless half.
#ifndef MOY_INPUT_DRIVERS
#define MOY_INPUT_DRIVERS 1
#endif

static const qstr NAME_Q[MOY_INPUT_BUTTONS] = {
    MP_QSTR_left, MP_QSTR_right, MP_QSTR_up, MP_QSTR_down, MP_QSTR_a, MP_QSTR_b,
    MP_QSTR_run, MP_QSTR_home, MP_QSTR_x, MP_QSTR_y, MP_QSTR_stop, MP_QSTR_save,
    MP_QSTR_share, MP_QSTR_select, MP_QSTR_start, MP_QSTR_full, MP_QSTR_l, MP_QSTR_r,
};

static const mp_rom_obj_tuple_t names_obj = {
    {&mp_type_tuple}, MOY_INPUT_BUTTONS, {
        MP_ROM_QSTR(MP_QSTR_left), MP_ROM_QSTR(MP_QSTR_right), MP_ROM_QSTR(MP_QSTR_up),
        MP_ROM_QSTR(MP_QSTR_down), MP_ROM_QSTR(MP_QSTR_a), MP_ROM_QSTR(MP_QSTR_b),
        MP_ROM_QSTR(MP_QSTR_run), MP_ROM_QSTR(MP_QSTR_home), MP_ROM_QSTR(MP_QSTR_x),
        MP_ROM_QSTR(MP_QSTR_y), MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_QSTR(MP_QSTR_save),
        MP_ROM_QSTR(MP_QSTR_share), MP_ROM_QSTR(MP_QSTR_select), MP_ROM_QSTR(MP_QSTR_start),
        MP_ROM_QSTR(MP_QSTR_full), MP_ROM_QSTR(MP_QSTR_l), MP_ROM_QSTR(MP_QSTR_r),
    }
};

static const mp_rom_obj_tuple_t host_names_obj = {
    {&mp_type_tuple}, MOY_INPUT_HOST_BUTTONS, {
        MP_ROM_QSTR(MP_QSTR_left), MP_ROM_QSTR(MP_QSTR_right), MP_ROM_QSTR(MP_QSTR_up),
        MP_ROM_QSTR(MP_QSTR_down), MP_ROM_QSTR(MP_QSTR_a), MP_ROM_QSTR(MP_QSTR_b),
        MP_ROM_QSTR(MP_QSTR_run), MP_ROM_QSTR(MP_QSTR_home),
    }
};

// A coordinate: an int, or a float truncated toward zero.
static int32_t coord(mp_obj_t o) {
    if (mp_obj_is_float(o)) {
        return (int32_t)mp_obj_get_float(o);
    }
    return (int32_t)mp_obj_get_int(o);
}

static uint32_t now_ms(void) {
    return (uint32_t)mp_hal_ticks_ms() & (MOY_INPUT_TICKS_PERIOD - 1u);
}

// A button name's bit, or -1. A qstr is compared by number, any other str by
// its bytes.
static int name_bit(mp_obj_t name) {
    if (mp_obj_is_qstr(name)) {
        qstr q = MP_OBJ_QSTR_VALUE(name);
        for (int i = 0; i < (int)MOY_INPUT_BUTTONS; i++) {
            if (NAME_Q[i] == q) {
                return i;
            }
        }
        return -1;
    }
    if (!mp_obj_is_str(name)) {
        return -1;
    }
    size_t n;
    const char *s = mp_obj_str_get_data(name, &n);
    for (int i = 0; i < (int)MOY_INPUT_BUTTONS; i++) {
        if (strlen(MOY_INPUT_NAMES[i]) == n && memcmp(MOY_INPUT_NAMES[i], s, n) == 0) {
            return i;
        }
    }
    return -1;
}

static MP_NORETURN void check_fail(int rc) {
    if (rc == MOY_INPUT_FULL) {
        mp_raise_OSError(MP_ENOSPC);
    }
    if (rc == MOY_INPUT_NOMEM) {
        mp_raise_type(&mp_type_MemoryError);
    }
    if (rc == MOY_INPUT_STALE) {
        mp_raise_ValueError(MP_ERROR_TEXT("stale input handle"));
    }
    mp_raise_ValueError(MP_ERROR_TEXT("input: refused"));
}

static void check(int rc) {
    if (rc != MOY_INPUT_OK) {
        check_fail(rc);
    }
}

// -- the table ---------------------------------------------------------------------

typedef struct {
    mp_obj_base_t base;
    moy_input_t *t;
    bool kernel;
    mp_obj_t pointer;
    mp_obj_t dict;                  // the shell's own attributes
    mp_obj_t srcs[MOY_INPUT_SOURCES];
    mp_obj_t order;                 // the last order button_masks packed for
    uint8_t perm[MOY_INPUT_BUTTONS];   // its name i's bit, 0xFF for none
    uint8_t order_n;
    bool order_prefix;              // order is NAMES[:order_n]
} input_table_obj_t;

typedef struct {
    mp_obj_base_t base;
    input_table_obj_t *table;
    uint32_t h;
    mp_obj_t name;
} input_source_obj_t;

typedef struct {
    mp_obj_base_t base;
    moy_input_ptr_t p;
} input_pointer_obj_t;

static const mp_obj_type_t input_table_type;
static const mp_obj_type_t host_table_type;
static const mp_obj_type_t input_source_type;
static const mp_obj_type_t input_pointer_type;

static input_table_obj_t *table_of(mp_obj_t o) {
    input_table_obj_t *s = MP_OBJ_TO_PTR(o);
    if (s->t == NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("input table released"));
    }
    return s;
}

static input_table_obj_t *table_new(const mp_obj_type_t *type, moy_input_t *t, bool kernel) {
    input_table_obj_t *s = mp_obj_malloc_with_finaliser(input_table_obj_t, type);
    s->t = t;
    s->kernel = kernel;
    s->pointer = mp_const_none;
    s->dict = mp_obj_new_dict(0);
    for (size_t i = 0; i < MOY_INPUT_SOURCES; i++) {
        s->srcs[i] = MP_OBJ_NULL;
    }
    s->order = MP_OBJ_NULL;
    return s;
}

static mp_obj_t table_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw,
                               const mp_obj_t *args) {
    (void)args;
    mp_arg_check_num(n_args, n_kw, 0, 0, false);
    uint8_t n = type == &host_table_type ? MOY_INPUT_HOST_BUTTONS : MOY_INPUT_BUTTONS;
    moy_input_t *t = moy_input_new(n);
    if (t == NULL) {
        mp_raise_type(&mp_type_MemoryError);
    }
    return MP_OBJ_FROM_PTR(table_new(type, t, false));
}

static mp_obj_t table_del(mp_obj_t self_in) {
    input_table_obj_t *s = MP_OBJ_TO_PTR(self_in);
    if (s->t != NULL && !s->kernel) {
        moy_input_free(s->t);
    }
    s->t = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_del_obj, table_del);

static mp_obj_t source_of(input_table_obj_t *s, uint32_t h, mp_obj_t name) {
    uint32_t slot = h & 0xFFu;
    if (s->srcs[slot] == MP_OBJ_NULL) {
        input_source_obj_t *o = mp_obj_malloc(input_source_obj_t, &input_source_type);
        o->table = s;
        o->h = h;
        o->name = name;
        s->srcs[slot] = MP_OBJ_FROM_PTR(o);
    }
    return s->srcs[slot];
}

static mp_obj_t table_source(size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    enum { ARG_name, ARG_player };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_name, MP_ARG_REQUIRED | MP_ARG_OBJ, {.u_obj = MP_OBJ_NULL} },
        { MP_QSTR_player, MP_ARG_INT, {.u_int = 0} },
    };
    mp_arg_val_t a[2];
    mp_arg_parse_all(n_args - 1, pos + 1, kw, 2, allowed, a);
    input_table_obj_t *s = table_of(pos[0]);
    mp_int_t player = a[ARG_player].u_int;
    if (player < 0 || player >= (mp_int_t)MOY_INPUT_PLAYERS) {
        mp_raise_ValueError(MP_ERROR_TEXT("player out of range"));
    }
    uint32_t h;
    check(moy_input_source(s->t, mp_obj_str_get_str(a[ARG_name].u_obj), (uint8_t)player, &h));
    return source_of(s, h, a[ARG_name].u_obj);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(table_source_obj, 2, table_source);

#define TABLE_VERB(fn, call) \
    static mp_obj_t fn(mp_obj_t self_in) { \
        call(table_of(self_in)->t); \
        return mp_const_none; \
    } \
    static MP_DEFINE_CONST_FUN_OBJ_1(fn##_obj, fn)

// begin_frame(now=0): the merge, on the caller's clock in ms (0: none, so
// nothing repeats).
static mp_obj_t table_begin_frame(size_t n_args, const mp_obj_t *args) {
    uint32_t now = n_args > 1 && args[1] != mp_const_none ? (uint32_t)mp_obj_get_int(args[1]) : 0;
    moy_input_begin_frame(table_of(args[0])->t, now);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(table_begin_frame_obj, 1, 2, table_begin_frame);

TABLE_VERB(table_release_all, moy_input_release_all);
TABLE_VERB(table_spend_edges, moy_input_spend_edges);
TABLE_VERB(table_spend_key, moy_input_spend_key);
TABLE_VERB(table_clear_edges, moy_input_clear_edges);
TABLE_VERB(table_keep_edges, moy_input_keep_edges);
TABLE_VERB(table_tick_edges, moy_input_tick_edges);
TABLE_VERB(table_drop_edges, moy_input_drop_edges);

static uint8_t player_arg(size_t n_args, const mp_obj_t *args, size_t i) {
    if (n_args <= i || args[i] == mp_const_none) {
        return MOY_INPUT_UNION;
    }
    mp_int_t p = mp_obj_get_int(args[i]);
    return (p < 0 || p >= (mp_int_t)MOY_INPUT_PLAYERS) ? MOY_INPUT_PLAYERS : (uint8_t)p;
}

static mp_obj_t table_held(size_t n_args, const mp_obj_t *args) {
    input_table_obj_t *s = table_of(args[0]);
    int b = name_bit(args[1]);
    uint32_t h, p;
    moy_input_masks(s->t, player_arg(n_args, args, 2), &h, &p);
    return mp_obj_new_bool(b >= 0 && (h >> b) & 1u);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(table_held_obj, 2, 3, table_held);

static mp_obj_t table_pressed(size_t n_args, const mp_obj_t *args) {
    input_table_obj_t *s = table_of(args[0]);
    int b = name_bit(args[1]);
    uint32_t h, p;
    moy_input_masks(s->t, player_arg(n_args, args, 2), &h, &p);
    return mp_obj_new_bool(b >= 0 && (p >> b) & 1u);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(table_pressed_obj, 2, 3, table_pressed);

// repeats(name): this frame's repeats of a button (and steps added to it);
// steps(name): its press edge and those.
static mp_obj_t table_repeats(mp_obj_t self_in, mp_obj_t name) {
    int b = name_bit(name);
    return MP_OBJ_NEW_SMALL_INT(b >= 0 ? moy_input_repeats(table_of(self_in)->t, (uint8_t)b) : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_repeats_obj, table_repeats);

static mp_obj_t table_steps(mp_obj_t self_in, mp_obj_t name) {
    input_table_obj_t *s = table_of(self_in);
    int b = name_bit(name);
    if (b < 0) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    uint32_t h, p;
    moy_input_masks(s->t, MOY_INPUT_UNION, &h, &p);
    return MP_OBJ_NEW_SMALL_INT(((p >> b) & 1u) + moy_input_repeats(s->t, (uint8_t)b));
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_steps_obj, table_steps);

static mp_obj_t table_add_steps(mp_obj_t self_in, mp_obj_t name, mp_obj_t n) {
    int b = name_bit(name);
    mp_int_t k = mp_obj_get_int(n);
    if (b >= 0 && k > 0) {
        check(moy_input_add_steps(table_of(self_in)->t, (uint8_t)b, (uint32_t)k));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(table_add_steps_obj, table_add_steps);

static mp_obj_t table_add_key_repeats(mp_obj_t self_in, mp_obj_t ev, mp_obj_t n) {
    mp_int_t k = mp_obj_get_int(n);
    if (k > 0) {
        check(moy_input_add_key_repeats(table_of(self_in)->t, (int32_t)mp_obj_get_int(ev),
                                        (uint32_t)k));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(table_add_key_repeats_obj, table_add_key_repeats);

static mp_obj_t table_add_wheel(mp_obj_t self_in, mp_obj_t dx, mp_obj_t dy) {
    moy_input_add_wheel(table_of(self_in)->t, (int32_t)mp_obj_get_int(dx), (int32_t)mp_obj_get_int(dy));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(table_add_wheel_obj, table_add_wheel);

static mp_obj_t table_set_repeat(mp_obj_t self_in, mp_obj_t delay, mp_obj_t rate) {
    moy_input_set_repeat(table_of(self_in)->t, mp_obj_get_int(delay), mp_obj_get_int(rate));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(table_set_repeat_obj, table_set_repeat);

static mp_obj_t table_released(mp_obj_t self_in, mp_obj_t name) {
    int b = name_bit(name);
    return mp_obj_new_bool(b >= 0 && (moy_input_released(table_of(self_in)->t) >> b) & 1u);
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_released_obj, table_released);

static mp_obj_t table_any_held(mp_obj_t self_in) {
    uint32_t h, p;
    moy_input_masks(table_of(self_in)->t, MOY_INPUT_UNION, &h, &p);
    return mp_obj_new_bool(h != 0);
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_any_held_obj, table_any_held);

static mp_obj_t table_any_pressed(mp_obj_t self_in) {
    uint32_t h, p;
    moy_input_masks(table_of(self_in)->t, MOY_INPUT_UNION, &h, &p);
    return mp_obj_new_bool(p != 0);
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_any_pressed_obj, table_any_pressed);

static mp_obj_t names_set(uint32_t bits) {
    mp_obj_t set = mp_obj_new_set(0, NULL);
    for (size_t i = 0; i < MOY_INPUT_BUTTONS; i++) {
        if (bits & (1u << i)) {
            mp_obj_set_store(set, MP_OBJ_NEW_QSTR(NAME_Q[i]));
        }
    }
    return set;
}

static mp_obj_t table_held_names(mp_obj_t self_in) {
    uint32_t h, p;
    moy_input_masks(table_of(self_in)->t, MOY_INPUT_UNION, &h, &p);
    return names_set(h);
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_held_names_obj, table_held_names);

static mp_obj_t table_kept_names(mp_obj_t self_in) {
    return names_set(moy_input_kept(table_of(self_in)->t));
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_kept_names_obj, table_kept_names);

static void order_bind(input_table_obj_t *s, mp_obj_t order) {
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(order, &n, &items);
    if (n > MOY_INPUT_BUTTONS) {
        mp_raise_ValueError(MP_ERROR_TEXT("order: too many names"));
    }
    bool prefix = true;
    for (size_t i = 0; i < n; i++) {
        int b = name_bit(items[i]);
        s->perm[i] = b < 0 ? 0xFFu : (uint8_t)b;
        prefix = prefix && b == (int)i;
    }
    s->order = order;
    s->order_n = (uint8_t)n;
    s->order_prefix = prefix;
}

static uint32_t order_pack(const input_table_obj_t *s, uint32_t bits) {
    if (s->order_prefix) {
        return bits & ((1u << s->order_n) - 1u);
    }
    uint32_t out = 0;
    for (uint8_t i = 0; i < s->order_n; i++) {
        uint8_t b = s->perm[i];
        if (b != 0xFFu && (bits >> b) & 1u) {
            out |= 1u << i;
        }
    }
    return out;
}

// button_masks(order, player=None, out=None) -> (held, pressed), or `out` filled.
static mp_obj_t table_button_masks(size_t n_args, const mp_obj_t *args) {
    input_table_obj_t *s = table_of(args[0]);
    if (s->order != args[1]) {
        order_bind(s, args[1]);
    }
    uint32_t h, p;
    moy_input_masks(s->t, player_arg(n_args, args, 2), &h, &p);
    mp_obj_t hv = MP_OBJ_NEW_SMALL_INT(order_pack(s, h));
    mp_obj_t pv = MP_OBJ_NEW_SMALL_INT(order_pack(s, p));
    if (n_args > 3 && args[3] != mp_const_none) {
        mp_obj_subscr(args[3], MP_OBJ_NEW_SMALL_INT(0), hv);
        mp_obj_subscr(args[3], MP_OBJ_NEW_SMALL_INT(1), pv);
        return args[3];
    }
    mp_obj_t t[2] = {hv, pv};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(table_button_masks_obj, 2, 4, table_button_masks);

static mp_obj_t table_set_button(mp_obj_t self_in, mp_obj_t name, mp_obj_t held);

static mp_obj_t table_source_players(mp_obj_t self_in) {
    uint8_t out[MOY_INPUT_SOURCES];
    uint8_t n = moy_input_players(table_of(self_in)->t, out);
    mp_obj_t items[MOY_INPUT_SOURCES];
    for (uint8_t i = 0; i < n; i++) {
        items[i] = MP_OBJ_NEW_SMALL_INT(out[i]);
    }
    return mp_obj_new_tuple(n, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_source_players_obj, table_source_players);

static mp_obj_t table_player_count(mp_obj_t self_in) {
    uint8_t out[MOY_INPUT_SOURCES];
    return MP_OBJ_NEW_SMALL_INT(moy_input_players(table_of(self_in)->t, out));
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_player_count_obj, table_player_count);

static mp_obj_t table_multi(mp_obj_t self_in) {
    return mp_obj_new_bool(moy_input_multi(table_of(self_in)->t));
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_multi_obj, table_multi);

// news() -> the name of the source that brought news since the last ask
// (moy_input_news), or None.
static mp_obj_t table_news(mp_obj_t self_in) {
    input_table_obj_t *s = table_of(self_in);
    uint32_t h;
    char name[MOY_INPUT_NAME + 1];
    if (!moy_input_news(s->t, &h) || moy_input_source_name(s->t, h, name, sizeof(name))) {
        return mp_const_none;
    }
    return mp_obj_new_str(name, strlen(name));
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_news_obj, table_news);

static void set_held(input_table_obj_t *s, uint32_t h, mp_obj_t name, mp_obj_t held) {
    int b = name_bit(name);
    if (b < 0 || b >= moy_input_nbuttons(s->t)) {
        mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("unknown button: %s"),
                          mp_obj_is_str(name) ? mp_obj_str_get_str(name) : "?");
    }
    check(moy_input_set_held(s->t, h, (uint8_t)b, mp_obj_is_true(held)));
}

static mp_obj_t table_set_button(mp_obj_t self_in, mp_obj_t name, mp_obj_t held) {
    input_table_obj_t *s = table_of(self_in);
    uint32_t h;
    check(moy_input_source(s->t, "local", 0, &h));
    set_held(s, h, name, held);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(table_set_button_obj, table_set_button);

static mp_obj_t table_apply_pointer(mp_obj_t self_in, mp_obj_t ptr);
static MP_DEFINE_CONST_FUN_OBJ_2(table_apply_pointer_obj, table_apply_pointer);
static mp_obj_t table_contacts(mp_obj_t self_in, mp_obj_t ptr, mp_obj_t buf);
static MP_DEFINE_CONST_FUN_OBJ_3(table_contacts_obj, table_contacts);

// -- the event rings: readers (moy_input.h) -------------------------------------------


// time.ticks_us's mask, at most the boards' 2^30 so a stamp is a small int.
static inline uint32_t ev_ticks_mask(void) {
    mp_uint_t p = MICROPY_PY_TIME_TICKS_PERIOD;
    return p == 0 || p > (1u << 30) ? (1u << 30) - 1u : (uint32_t)(p - 1u);
}

// reader(kinds=EV_ALL, only=0) -> a reader's number; `only` a ring source's
// handle, the one source it reads (moy_input_reader_only)
static mp_obj_t table_reader(size_t n_args, const mp_obj_t *args) {
    int r;
    moy_input_t *t = table_of(args[0])->t;
    uint32_t kinds = n_args > 1 ? (uint32_t)mp_obj_get_int(args[1]) : MOY_EV_ALL;
    check(moy_input_reader(t, kinds, &r));
    if (n_args > 2) {
        int rc = moy_input_reader_only(t, r, (uint32_t)mp_obj_get_int(args[2]));
        if (rc != MOY_INPUT_OK) {
            moy_input_reader_free(t, r);
            check(rc);
        }
    }
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(table_reader_obj, 1, 3, table_reader);

static mp_obj_t table_reader_free(mp_obj_t self_in, mp_obj_t r) {
    check(moy_input_reader_free(table_of(self_in)->t, mp_obj_get_int(r)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_reader_free_obj, table_reader_free);

// events(into, r) -> n: reader r's records into `into` (an array('i'), MOY_EV_FIELDS
// ints a record, as many as fit), each stamp on time.ticks_us's clock.
// Allocates nothing.
static mp_obj_t table_events(mp_obj_t self_in, mp_obj_t into, mp_obj_t r_in) {
    input_table_obj_t *s = table_of(self_in);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(into, &bi, MP_BUFFER_WRITE);
    if (bi.typecode != 'i' && bi.typecode != 'I') {
        mp_raise_TypeError(MP_ERROR_TEXT("events: an array('i')"));
    }
    int r = mp_obj_get_int(r_in);
    size_t cap = bi.len / (sizeof(int32_t) * MOY_EV_FIELDS);
    int32_t *w = bi.buf;
    uint32_t clock = moy_input_now_us();
    uint32_t ticks = (uint32_t)mp_hal_ticks_us();
    moy_event_t chunk[8];
    size_t k = 0;
    while (k < cap) {
        size_t want = cap - k < 8 ? cap - k : 8;
        size_t got = moy_input_events(s->t, r, chunk, want);
        for (size_t i = 0; i < got; i++, k++) {
            const moy_event_t *e = &chunk[i];
            int32_t *f = &w[k * MOY_EV_FIELDS];
            f[MOY_EV_F_T] = (int32_t)((ticks - (clock - e->t_us)) & ev_ticks_mask());
            f[MOY_EV_F_SRC] = e->src;
            f[MOY_EV_F_KIND] = e->kind;
            f[MOY_EV_F_PROV] = e->prov;
            f[MOY_EV_F_A] = e->a;
            f[MOY_EV_F_ID] = e->id;
            f[MOY_EV_F_B] = (int32_t)e->b;
        }
        if (got < want) {
            break;
        }
    }
    return MP_OBJ_NEW_SMALL_INT(k);
}
static MP_DEFINE_CONST_FUN_OBJ_3(table_events_obj, table_events);

static mp_obj_t table_pending(mp_obj_t self_in, mp_obj_t r) {
    return MP_OBJ_NEW_SMALL_INT(moy_input_pending(table_of(self_in)->t, mp_obj_get_int(r)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_pending_obj, table_pending);

// -- ring sources (moy_input.h): a lease's or a device API's ----------------------

typedef struct {
    mp_obj_base_t base;
    mp_obj_t table;
    uint32_t h;
    bool edge;                      // a moy_edge pin's: close() is moy_edge_close
    moy_input_isr_t w;              // an ISR source's writer, for post()
} input_ring_obj_t;

static const mp_obj_type_t input_ring_type;

static input_ring_obj_t *ring_new_obj(mp_obj_t table, uint32_t h, bool edge) {
    input_ring_obj_t *o = mp_obj_malloc(input_ring_obj_t, &input_ring_type);
    o->table = table;
    o->h = h;
    o->edge = edge;
    o->w.mux = NULL;
    o->w.ring = NULL;
    moy_input_isr_attach(table_of(table)->t, h, &o->w);     // BAD, and no writer, unless ISR
    return o;
}

// ring_source(name, prov, depth=EV_DEPTH) -> a source that is its ring alone
static mp_obj_t table_ring_source(size_t n_args, const mp_obj_t *args) {
    uint32_t depth = n_args > 3 ? (uint32_t)mp_obj_get_int(args[3]) : MOY_EV_DEPTH;
    uint32_t h;
    check(moy_input_ring_open(table_of(args[0])->t, mp_obj_str_get_str(args[1]),
                              (uint8_t)mp_obj_get_int(args[2]), depth, &h));
    return MP_OBJ_FROM_PTR(ring_new_obj(args[0], h, false));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(table_ring_source_obj, 3, 4, table_ring_source);

// src_name(src) -> the name of the source whose records carry `src`, or None
static mp_obj_t table_src_name(mp_obj_t self_in, mp_obj_t src) {
    char name[MOY_INPUT_NAME + 1];
    if (moy_input_src_name(table_of(self_in)->t, (uint16_t)mp_obj_get_int(src), name,
                           sizeof(name)) != MOY_INPUT_OK) {
        return mp_const_none;
    }
    return mp_obj_new_str(name, strlen(name));
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_src_name_obj, table_src_name);

// radio(kind, up, why=0) -> True where the radio's state changed (moy_input.h,
// the radios); a host or a browser posts its stand-in's this way
static mp_obj_t table_radio(size_t n_args, const mp_obj_t *args) {
    bool changed;
    check(moy_input_radio(table_of(args[0])->t, (uint8_t)mp_obj_get_int(args[1]),
                          mp_obj_is_true(args[2]),
                          n_args > 3 ? (uint32_t)mp_obj_get_int_truncated(args[3]) : 0u, &changed));
    return mp_obj_new_bool(changed);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(table_radio_obj, 3, 4, table_radio);

// radio_source() -> the handle of the ring source "radio", opened by the first ask
static mp_obj_t table_radio_source(mp_obj_t self_in) {
    uint32_t h;
    check(moy_input_radio_source(table_of(self_in)->t, &h));
    return mp_obj_new_int_from_uint(h);
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_radio_source_obj, table_radio_source);

// radio_up(kind) -> whether that radio is up
static mp_obj_t table_radio_up(mp_obj_t self_in, mp_obj_t kind) {
    return mp_obj_new_bool(moy_input_radio_up(table_of(self_in)->t, (uint8_t)mp_obj_get_int(kind)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_radio_up_obj, table_radio_up);

// post(kind, a=0, id=0, b=0): a record into the ring, through the ISR writer on
// an ISR source.
static mp_obj_t ring_post(size_t n_args, const mp_obj_t *args) {
    input_ring_obj_t *o = MP_OBJ_TO_PTR(args[0]);
    mp_int_t v[4] = {0, 0, 0, 0};
    for (size_t i = 1; i < n_args; i++) {
        v[i - 1] = mp_obj_get_int_truncated(args[i]);
    }
    if (v[0] <= MOY_EV_NONE || v[0] >= MOY_EV_LOST) {
        check(MOY_INPUT_BAD);
    }
    if (o->w.ring != NULL) {
        moy_input_isr_put(&o->w, (uint8_t)v[0], (uint16_t)v[1], (uint16_t)v[2], (uint32_t)v[3]);
        return mp_const_none;
    }
    check(moy_input_post(table_of(o->table)->t, o->h, (uint8_t)v[0], (uint16_t)v[1],
                         (uint16_t)v[2], (uint32_t)v[3]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(ring_post_obj, 2, 5, ring_post);

// ring() -> (depth, count, drops, prov, internal, src)
static mp_obj_t ring_ring(mp_obj_t self_in) {
    input_ring_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_input_ring_info_t g;
    check(moy_input_ring_info(table_of(o->table)->t, o->h, &g));
    mp_obj_t items[6] = {
        mp_obj_new_int_from_uint(g.depth), mp_obj_new_int_from_uint(g.count),
        mp_obj_new_int_from_uint(g.drops), MP_OBJ_NEW_SMALL_INT(g.prov),
        mp_obj_new_bool(g.internal), MP_OBJ_NEW_SMALL_INT(g.src),
    };
    return mp_obj_new_tuple(6, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ring_ring_obj, ring_ring);

static mp_obj_t ring_close(mp_obj_t self_in) {
    input_ring_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_input_isr_detach(&o->w);
    #ifdef MOY_ON_BOARD
    if (o->edge) {
        check(moy_edge_close(o->h));
        return mp_const_none;
    }
    #endif
    check(moy_input_ring_close(table_of(o->table)->t, o->h));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ring_close_obj, ring_close);

#ifdef MOY_ON_BOARD
// drive(n, period_us): an edge loop pin's n level changes (moy_edge_drive).
static mp_obj_t ring_drive(mp_obj_t self_in, mp_obj_t n, mp_obj_t period_us) {
    input_ring_obj_t *o = MP_OBJ_TO_PTR(self_in);
    check(o->edge ? moy_edge_drive(o->h, (uint32_t)mp_obj_get_int(n),
                                   (uint32_t)mp_obj_get_int(period_us)) : MOY_INPUT_BAD);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(ring_drive_obj, ring_drive);

static mp_obj_t ring_driving(mp_obj_t self_in) {
    input_ring_obj_t *o = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_int_from_uint(moy_edge_driving(o->h));
}
static MP_DEFINE_CONST_FUN_OBJ_1(ring_driving_obj, ring_driving);
#endif

static void ring_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    input_ring_obj_t *o = MP_OBJ_TO_PTR(self_in);
    if (dest[0] == MP_OBJ_NULL) {
        if (attr == MP_QSTR_h) {
            dest[0] = mp_obj_new_int_from_uint(o->h);
        } else {
            dest[1] = MP_OBJ_SENTINEL;      // the locals dict
        }
    }
}

static const mp_rom_map_elem_t ring_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_post), MP_ROM_PTR(&ring_post_obj) },
    { MP_ROM_QSTR(MP_QSTR_ring), MP_ROM_PTR(&ring_ring_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&ring_close_obj) },
    #ifdef MOY_ON_BOARD
    { MP_ROM_QSTR(MP_QSTR_drive), MP_ROM_PTR(&ring_drive_obj) },
    { MP_ROM_QSTR(MP_QSTR_driving), MP_ROM_PTR(&ring_driving_obj) },
    #endif
};
static MP_DEFINE_CONST_DICT(ring_locals, ring_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    input_ring_type, MP_QSTR_RingSource, MP_TYPE_FLAG_NONE,
    attr, ring_attr,
    locals_dict, &ring_locals
    );

#define TABLE_LOCALS(buttons) \
    { MP_ROM_QSTR(MP_QSTR_BUTTONS), MP_ROM_PTR(buttons) }, \
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&table_del_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_source), MP_ROM_PTR(&table_source_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_begin_frame), MP_ROM_PTR(&table_begin_frame_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_release_all), MP_ROM_PTR(&table_release_all_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_spend_edges), MP_ROM_PTR(&table_spend_edges_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_spend_key), MP_ROM_PTR(&table_spend_key_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_clear_edges), MP_ROM_PTR(&table_clear_edges_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_keep_edges), MP_ROM_PTR(&table_keep_edges_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_tick_edges), MP_ROM_PTR(&table_tick_edges_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_drop_edges), MP_ROM_PTR(&table_drop_edges_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_held), MP_ROM_PTR(&table_held_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_pressed), MP_ROM_PTR(&table_pressed_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_released), MP_ROM_PTR(&table_released_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_repeats), MP_ROM_PTR(&table_repeats_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_steps), MP_ROM_PTR(&table_steps_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_add_steps), MP_ROM_PTR(&table_add_steps_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_add_key_repeats), MP_ROM_PTR(&table_add_key_repeats_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_add_wheel), MP_ROM_PTR(&table_add_wheel_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_set_repeat), MP_ROM_PTR(&table_set_repeat_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_any_held), MP_ROM_PTR(&table_any_held_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_any_pressed), MP_ROM_PTR(&table_any_pressed_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_held_names), MP_ROM_PTR(&table_held_names_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_kept_names), MP_ROM_PTR(&table_kept_names_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_button_masks), MP_ROM_PTR(&table_button_masks_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_source_players), MP_ROM_PTR(&table_source_players_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_player_count), MP_ROM_PTR(&table_player_count_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_multi), MP_ROM_PTR(&table_multi_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_news), MP_ROM_PTR(&table_news_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_apply_pointer), MP_ROM_PTR(&table_apply_pointer_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_contacts), MP_ROM_PTR(&table_contacts_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_set_button), MP_ROM_PTR(&table_set_button_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_set_held), MP_ROM_PTR(&table_set_button_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_reader), MP_ROM_PTR(&table_reader_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_reader_free), MP_ROM_PTR(&table_reader_free_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_events), MP_ROM_PTR(&table_events_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_pending), MP_ROM_PTR(&table_pending_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_ring_source), MP_ROM_PTR(&table_ring_source_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_src_name), MP_ROM_PTR(&table_src_name_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_radio), MP_ROM_PTR(&table_radio_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_radio_source), MP_ROM_PTR(&table_radio_source_obj) }, \
    { MP_ROM_QSTR(MP_QSTR_radio_up), MP_ROM_PTR(&table_radio_up_obj) }

static const mp_rom_map_elem_t table_locals_table[] = { TABLE_LOCALS(&names_obj) };
static MP_DEFINE_CONST_DICT(table_locals, table_locals_table);

static const mp_rom_map_elem_t host_locals_table[] = { TABLE_LOCALS(&host_names_obj) };
static MP_DEFINE_CONST_DICT(host_locals, host_locals_table);

static void table_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    input_table_obj_t *s = MP_OBJ_TO_PTR(self_in);
    if (dest[0] == MP_OBJ_NULL) {
        if (attr == MP_QSTR_last_key) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(s->t ? moy_input_last_key(s->t) : 0);
            return;
        }
        if (attr == MP_QSTR_text_mode) {
            dest[0] = mp_obj_new_bool(s->t && moy_input_text_mode(s->t));
            return;
        }
        if (attr == MP_QSTR_key_event) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(s->t ? moy_input_key_event(s->t) : 0);
            return;
        }
        if (attr == MP_QSTR_typed) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(s->t ? moy_input_key_press(s->t) : 0);
            return;
        }
        if (attr == MP_QSTR_mods) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(s->t ? moy_input_mods(s->t) : 0);
            return;
        }
        if (attr == MP_QSTR_rep_word) {
            dest[0] = mp_obj_new_int_from_uint(s->t ? moy_input_rep_word(s->t) : 0);
            return;
        }
        if (attr == MP_QSTR_key_repeats || attr == MP_QSTR_repeat_key) {
            int32_t ev = 0;
            uint32_t n = s->t ? moy_input_key_repeats(s->t, &ev) : 0;
            dest[0] = MP_OBJ_NEW_SMALL_INT(attr == MP_QSTR_key_repeats ? (mp_int_t)n
                                                                       : moy_input_typed(ev));
            return;
        }
        if (attr == MP_QSTR_repeat) {
            int32_t d = 0, r = 0;
            if (s->t) {
                moy_input_get_repeat(s->t, &d, &r);
            }
            mp_obj_t pair[2] = { MP_OBJ_NEW_SMALL_INT(d), MP_OBJ_NEW_SMALL_INT(r) };
            dest[0] = mp_obj_new_tuple(2, pair);
            return;
        }
        if (attr == MP_QSTR_wheel_x || attr == MP_QSTR_wheel_y) {
            int32_t wx = 0, wy = 0;
            if (s->t) {
                moy_input_wheel(s->t, &wx, &wy);
            }
            dest[0] = MP_OBJ_NEW_SMALL_INT(attr == MP_QSTR_wheel_x ? wx : wy);
            return;
        }
        if (attr == MP_QSTR_pointer_buttons || attr == MP_QSTR_pointer_pressed) {
            uint8_t pr = 0, hd = s->t ? moy_input_pointer_buttons(s->t, &pr) : 0;
            dest[0] = MP_OBJ_NEW_SMALL_INT(attr == MP_QSTR_pointer_buttons ? hd : pr);
            return;
        }
        if (attr == MP_QSTR_cart_keys) {
            dest[0] = mp_obj_new_bool(s->t && moy_input_cart_keys(s->t));
            return;
        }
        if (attr == MP_QSTR_pointer) {
            dest[0] = s->pointer;
            return;
        }
        if (mp_map_lookup((mp_map_t *)&table_locals.map, MP_OBJ_NEW_QSTR(attr),
                          MP_MAP_LOOKUP) != NULL) {
            dest[1] = MP_OBJ_SENTINEL;      // a method, or BUTTONS: the type's locals
            return;
        }
        mp_map_elem_t *d = mp_map_lookup(mp_obj_dict_get_map(s->dict), MP_OBJ_NEW_QSTR(attr),
                                         MP_MAP_LOOKUP);
        if (d != NULL) {
            dest[0] = d->value;
        }
        return;
    }
    if (dest[0] != MP_OBJ_SENTINEL) {
        return;
    }
    mp_obj_t v = dest[1];
    if ((attr == MP_QSTR_last_key || attr == MP_QSTR_key_event) && v != MP_OBJ_NULL) {
        moy_input_set_last_key(table_of(self_in)->t, v == mp_const_none ? 0 : mp_obj_get_int(v));
    } else if (attr == MP_QSTR_text_mode && v != MP_OBJ_NULL) {
        moy_input_set_text_mode(table_of(self_in)->t, mp_obj_is_true(v));
    } else if (attr == MP_QSTR_cart_keys && v != MP_OBJ_NULL) {
        moy_input_set_cart_keys(table_of(self_in)->t, mp_obj_is_true(v));
    } else if (attr == MP_QSTR_pointer && v != MP_OBJ_NULL) {
        s->pointer = v;
    } else if (v == MP_OBJ_NULL) {
        mp_map_t *m = mp_obj_dict_get_map(s->dict);
        mp_map_elem_t *gone = mp_map_lookup(m, MP_OBJ_NEW_QSTR(attr), MP_MAP_LOOKUP_REMOVE_IF_FOUND);
        if (gone == NULL) {
            return;
        }
        gone->value = MP_OBJ_NULL;      // the slot lets go of it
    } else {
        mp_obj_dict_store(s->dict, MP_OBJ_NEW_QSTR(attr), v);
    }
    dest[0] = MP_OBJ_NULL;
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_table_type, MP_QSTR_InputTable, MP_TYPE_FLAG_NONE,
    make_new, table_make_new,
    attr, table_attr,
    locals_dict, &table_locals
    );

static MP_DEFINE_CONST_OBJ_TYPE(
    host_table_type, MP_QSTR_HostInputTable, MP_TYPE_FLAG_NONE,
    make_new, table_make_new,
    attr, table_attr,
    locals_dict, &host_locals
    );

// The C table under a Python input table (an InputTable or a
// HostInputTable, never a subclass), or NULL when `o` is neither or its
// table was released: what the Player's binding reads a run's input from.
moy_input_t *moy_input_table_of(mp_obj_t o) {
    const mp_obj_type_t *type = mp_obj_get_type(o);
    if (type != &input_table_type && type != &host_table_type) {
        return NULL;
    }
    return ((input_table_obj_t *)MP_OBJ_TO_PTR(o))->t;
}

// The drivers' table, one wrapper for the VM's life.
static mp_obj_t input_kernel(void) {
    mp_obj_t o = MP_STATE_VM(moy_input_kernel_obj);
    if (o == MP_OBJ_NULL) {
        moy_input_t *t = moy_input_kernel();
        if (t == NULL) {
            mp_raise_type(&mp_type_MemoryError);
        }
        o = MP_OBJ_FROM_PTR(table_new(&input_table_type, t, true));
        MP_STATE_VM(moy_input_kernel_obj) = o;
    }
    return o;
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_kernel_obj, input_kernel);

MP_REGISTER_ROOT_POINTER(mp_obj_t moy_input_kernel_obj);

#ifdef MOY_ON_BOARD
// edge(pin, depth=EV_DEPTH, loop=False) -> the pin's edges as a RingSource of
// the kernel table (moy_edge.h), stamped ISR; its close() frees the pin.
static mp_obj_t input_edge(size_t n_args, const mp_obj_t *args) {
    uint32_t depth = n_args > 1 ? (uint32_t)mp_obj_get_int(args[1]) : MOY_EV_DEPTH;
    bool loop = n_args > 2 && mp_obj_is_true(args[2]);
    mp_obj_t table = input_kernel();
    uint32_t h;
    check(moy_edge_open(mp_obj_get_int(args[0]), depth, loop, &h));
    input_ring_obj_t *o = ring_new_obj(table, h, true);
    moy_input_isr_detach(&o->w);    // the pin's ISR is its writer
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(input_edge_obj, 1, 3, input_edge);
#endif

// -- a source ----------------------------------------------------------------------

static mp_obj_t source_release_all(mp_obj_t self_in) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    check(moy_input_release(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(source_release_all_obj, source_release_all);

static mp_obj_t source_set_button(mp_obj_t self_in, mp_obj_t name, mp_obj_t held) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    set_held(table_of(MP_OBJ_FROM_PTR(o->table)), o->h, name, held);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(source_set_button_obj, source_set_button);

static mp_obj_t source_key(mp_obj_t self_in, mp_obj_t key) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    check(moy_input_key(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, mp_obj_get_int(key)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(source_key_obj, source_key);

static mp_obj_t source_scroll(mp_obj_t self, mp_obj_t dx, mp_obj_t dy) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self);
    check(moy_input_scroll(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, mp_obj_get_int(dx),
                           mp_obj_get_int(dy)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(source_scroll_obj, source_scroll);

// point(x, y, down, edge=False, fresh=True): this source's pointer sample.
static mp_obj_t source_point(size_t n_args, const mp_obj_t *args) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(args[0]);
    bool edge = n_args > 4 && mp_obj_is_true(args[4]);
    bool fresh = n_args <= 5 || mp_obj_is_true(args[5]);
    check(moy_input_point(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, coord(args[1]),
                          coord(args[2]), mp_obj_is_true(args[3]), edge, fresh));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(source_point_obj, 4, 6, source_point);

// contacts(seq): this source's contact set, each item (x, y, id, flags) in
// glass coordinates, ids from contact_id().
static mp_obj_t source_contacts(mp_obj_t self_in, mp_obj_t seq) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(seq, &n, &items);
    moy_input_contact_t c[MOY_INPUT_CONTACTS];
    if (n > MOY_INPUT_CONTACTS) {
        n = MOY_INPUT_CONTACTS;
    }
    for (size_t i = 0; i < n; i++) {
        mp_obj_t *f;
        mp_obj_get_array_fixed_n(items[i], 4, &f);
        c[i].x = coord(f[0]);
        c[i].y = coord(f[1]);
        c[i].id = (uint32_t)mp_obj_get_int_truncated(f[2]);
        c[i].flags = (uint8_t)mp_obj_get_int(f[3]);
    }
    check(moy_input_contacts(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, c, (uint8_t)n));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(source_contacts_obj, source_contacts);

static mp_obj_t source_held_names(mp_obj_t self_in) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    return names_set(moy_input_source_held(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h));
}
static MP_DEFINE_CONST_FUN_OBJ_1(source_held_names_obj, source_held_names);

// set_events(prov, depth): the source's ring made again (moy_input_source_events).
static mp_obj_t source_set_events(mp_obj_t self_in, mp_obj_t prov, mp_obj_t depth) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    check(moy_input_source_events(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h,
                                  (uint8_t)mp_obj_get_int(prov), (uint32_t)mp_obj_get_int(depth)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(source_set_events_obj, source_set_events);

// post(kind, a=0, id=0, b=0): a record of the producer's own.
static mp_obj_t source_post(size_t n_args, const mp_obj_t *args) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(args[0]);
    mp_int_t v[4] = {0, 0, 0, 0};
    for (size_t i = 1; i < n_args; i++) {
        v[i - 1] = mp_obj_get_int_truncated(args[i]);
    }
    check(moy_input_post(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, (uint8_t)v[0],
                         (uint16_t)v[1], (uint16_t)v[2], (uint32_t)v[3]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(source_post_obj, 2, 5, source_post);

// ring() -> (depth, count, drops, prov, internal, src): the source's ring.
static mp_obj_t source_ring(mp_obj_t self_in) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_input_ring_info_t g;
    check(moy_input_ring_info(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, &g));
    mp_obj_t items[6] = {
        mp_obj_new_int_from_uint(g.depth), mp_obj_new_int_from_uint(g.count),
        mp_obj_new_int_from_uint(g.drops), MP_OBJ_NEW_SMALL_INT(g.prov),
        mp_obj_new_bool(g.internal), MP_OBJ_NEW_SMALL_INT(g.src),
    };
    return mp_obj_new_tuple(6, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(source_ring_obj, source_ring);

static const mp_rom_map_elem_t source_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_set_events), MP_ROM_PTR(&source_set_events_obj) },
    { MP_ROM_QSTR(MP_QSTR_post), MP_ROM_PTR(&source_post_obj) },
    { MP_ROM_QSTR(MP_QSTR_ring), MP_ROM_PTR(&source_ring_obj) },
    { MP_ROM_QSTR(MP_QSTR_release_all), MP_ROM_PTR(&source_release_all_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_button), MP_ROM_PTR(&source_set_button_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_held), MP_ROM_PTR(&source_set_button_obj) },
    { MP_ROM_QSTR(MP_QSTR_key), MP_ROM_PTR(&source_key_obj) },
    { MP_ROM_QSTR(MP_QSTR_scroll), MP_ROM_PTR(&source_scroll_obj) },
    { MP_ROM_QSTR(MP_QSTR_held_names), MP_ROM_PTR(&source_held_names_obj) },
    { MP_ROM_QSTR(MP_QSTR_point), MP_ROM_PTR(&source_point_obj) },
    { MP_ROM_QSTR(MP_QSTR_contacts), MP_ROM_PTR(&source_contacts_obj) },
};
static MP_DEFINE_CONST_DICT(source_locals, source_locals_table);

static void source_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    input_source_obj_t *o = MP_OBJ_TO_PTR(self_in);
    if (dest[0] == MP_OBJ_NULL) {
        if (attr == MP_QSTR_state) {
            dest[0] = MP_OBJ_FROM_PTR(o->table);
        } else if (attr == MP_QSTR_name) {
            dest[0] = o->name;
        } else if (attr == MP_QSTR_h) {
            dest[0] = mp_obj_new_int_from_uint(o->h);
        } else if (attr == MP_QSTR_player) {
            uint8_t p;
            check(moy_input_source_player(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, &p));
            dest[0] = MP_OBJ_NEW_SMALL_INT(p);
        } else if (attr == MP_QSTR_last_key) {
            int32_t k;
            check(moy_input_source_key(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h, &k));
            dest[0] = MP_OBJ_NEW_SMALL_INT(k);
        } else if (attr == MP_QSTR_mods) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(
                moy_input_source_mods(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h));
        } else if (attr == MP_QSTR_pointer_buttons) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(
                moy_input_source_pointer_buttons(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h));
        } else if (attr == MP_QSTR_typing) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(
                moy_input_source_typing(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h));
        } else if (attr == MP_QSTR_own_repeat) {
            dest[0] = mp_obj_new_bool(
                moy_input_own_repeat(table_of(MP_OBJ_FROM_PTR(o->table))->t, o->h));
        } else {
            dest[1] = MP_OBJ_SENTINEL;
        }
        return;
    }
    if (dest[0] != MP_OBJ_SENTINEL || dest[1] == MP_OBJ_NULL) {
        return;
    }
    moy_input_t *t = table_of(MP_OBJ_FROM_PTR(o->table))->t;
    if (attr == MP_QSTR_player) {
        mp_int_t p = mp_obj_get_int(dest[1]);
        if (p < 0 || p >= (mp_int_t)MOY_INPUT_PLAYERS) {
            mp_raise_ValueError(MP_ERROR_TEXT("player out of range"));
        }
        check(moy_input_set_player(t, o->h, (uint8_t)p));
        dest[0] = MP_OBJ_NULL;
    } else if (attr == MP_QSTR_last_key) {
        check(moy_input_set_key(t, o->h, dest[1] == mp_const_none ? 0 : mp_obj_get_int(dest[1])));
        dest[0] = MP_OBJ_NULL;
    } else if (attr == MP_QSTR_mods) {
        check(moy_input_set_mods(t, o->h, (uint8_t)mp_obj_get_int(dest[1])));
        dest[0] = MP_OBJ_NULL;
    } else if (attr == MP_QSTR_pointer_buttons) {
        check(moy_input_set_pointer_buttons(t, o->h, (uint8_t)mp_obj_get_int(dest[1])));
        dest[0] = MP_OBJ_NULL;
    } else if (attr == MP_QSTR_typing) {
        check(moy_input_set_typing(t, o->h, dest[1] == mp_const_none ? 0 : mp_obj_get_int(dest[1])));
        dest[0] = MP_OBJ_NULL;
    } else if (attr == MP_QSTR_own_repeat) {
        check(moy_input_set_own_repeat(t, o->h, mp_obj_is_true(dest[1])));
        dest[0] = MP_OBJ_NULL;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_source_type, MP_QSTR_InputSource, MP_TYPE_FLAG_NONE,
    attr, source_attr,
    locals_dict, &source_locals
    );

// -- the pointer -------------------------------------------------------------------

static mp_obj_t pointer_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw,
                                 const mp_obj_t *args) {
    enum { ARG_w, ARG_h, ARG_idle_ms };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_w, MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0} },
        { MP_QSTR_h, MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0} },
        { MP_QSTR_idle_ms, MP_ARG_INT, {.u_int = MOY_INPUT_CURSOR_IDLE_MS} },
    };
    mp_arg_val_t a[3];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, 3, allowed, a);
    input_pointer_obj_t *o = mp_obj_malloc(input_pointer_obj_t, type);
    moy_input_ptr_init(&o->p, a[ARG_w].u_int, a[ARG_h].u_int, a[ARG_idle_ms].u_int, now_ms());
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t pointer_move(mp_obj_t self_in, mp_obj_t dx, mp_obj_t dy) {
    input_pointer_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_input_ptr_move(&o->p, coord(dx), coord(dy), now_ms());
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(pointer_move_obj, pointer_move);

static mp_obj_t pointer_place(mp_obj_t self_in, mp_obj_t x, mp_obj_t y) {
    input_pointer_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_input_ptr_place(&o->p, coord(x), coord(y), now_ms());
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(pointer_place_obj, pointer_place);

static mp_obj_t pointer_live(mp_obj_t self_in) {
    input_pointer_obj_t *o = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_bool(moy_input_ptr_live(&o->p, now_ms()));
}
static MP_DEFINE_CONST_FUN_OBJ_1(pointer_live_obj, pointer_live);

static mp_obj_t pointer_tick(mp_obj_t self_in, mp_obj_t now) {
    input_pointer_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_input_ptr_tick(&o->p, (uint32_t)mp_obj_get_int_truncated(now) & (MOY_INPUT_TICKS_PERIOD - 1u));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(pointer_tick_obj, pointer_tick);

static const mp_rom_map_elem_t pointer_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_move), MP_ROM_PTR(&pointer_move_obj) },
    { MP_ROM_QSTR(MP_QSTR_place), MP_ROM_PTR(&pointer_place_obj) },
    { MP_ROM_QSTR(MP_QSTR_live), MP_ROM_PTR(&pointer_live_obj) },
    { MP_ROM_QSTR(MP_QSTR_tick), MP_ROM_PTR(&pointer_tick_obj) },
};
static MP_DEFINE_CONST_DICT(pointer_locals, pointer_locals_table);

static int32_t *pointer_int(moy_input_ptr_t *p, qstr attr) {
    switch (attr) {
        case MP_QSTR_w: return &p->w;
        case MP_QSTR_h: return &p->h;
        case MP_QSTR_x: return &p->x;
        case MP_QSTR_y: return &p->y;
        case MP_QSTR_idle_ms: return &p->idle_ms;
        case MP_QSTR_div: return &p->div;
        case MP_QSTR__sampled: return (int32_t *)&p->sampled;
        case MP_QSTR__last_move: return (int32_t *)&p->last_move;
        default: return NULL;
    }
}

static bool *pointer_flag(moy_input_ptr_t *p, qstr attr) {
    switch (attr) {
        case MP_QSTR_click: return &p->click;
        case MP_QSTR_down: return &p->down;
        case MP_QSTR_cancel: return &p->cancel;
        case MP_QSTR_hovers: return &p->hovers;
        case MP_QSTR_fresh: return &p->fresh;
        case MP_QSTR_visible: return &p->visible;
        case MP_QSTR_touched: return &p->touched;
        default: return NULL;
    }
}

static void pointer_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    input_pointer_obj_t *o = MP_OBJ_TO_PTR(self_in);
    int32_t *i = pointer_int(&o->p, attr);
    bool *f = i ? NULL : pointer_flag(&o->p, attr);
    if (dest[0] == MP_OBJ_NULL) {
        if (i) {
            dest[0] = MP_OBJ_NEW_SMALL_INT(*i);
        } else if (f) {
            dest[0] = mp_obj_new_bool(*f);
        } else {
            dest[1] = MP_OBJ_SENTINEL;
        }
        return;
    }
    if (dest[0] != MP_OBJ_SENTINEL || dest[1] == MP_OBJ_NULL) {
        return;
    }
    if (i) {
        *i = mp_obj_is_float(dest[1]) ? coord(dest[1]) : (int32_t)mp_obj_get_int_truncated(dest[1]);
        if (attr == MP_QSTR__sampled || attr == MP_QSTR__last_move) {
            *i &= (int32_t)(MOY_INPUT_TICKS_PERIOD - 1u);
        }
        dest[0] = MP_OBJ_NULL;
    } else if (f) {
        *f = mp_obj_is_true(dest[1]);
        dest[0] = MP_OBJ_NULL;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_pointer_type, MP_QSTR_Pointer, MP_TYPE_FLAG_NONE,
    make_new, pointer_make_new,
    attr, pointer_attr,
    locals_dict, &pointer_locals
    );

// The cursor a Pointer holds, or NULL for another object: what native/moy_app
// binds its surface rows to.
moy_input_ptr_t *moy_input_pointer_ptr(mp_obj_t o) {
    if (!mp_obj_is_type(o, &input_pointer_type)) {
        return NULL;
    }
    return &((input_pointer_obj_t *)MP_OBJ_TO_PTR(o))->p;
}

bool moy_input_pointer_at(mp_obj_t o, int32_t *x, int32_t *y, bool *shown) {
    const moy_input_ptr_t *p = moy_input_pointer_ptr(o);
    if (p == NULL) {
        return false;
    }
    *x = p->x;
    *y = p->y;
    *shown = p->visible && p->touched;
    return true;
}

// apply_pointer(pointer) -> P_HELD | P_CLICK: the frame's sample into it.
static mp_obj_t table_apply_pointer(mp_obj_t self_in, mp_obj_t ptr) {
    if (!mp_obj_is_type(ptr, &input_pointer_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("apply_pointer: not a Pointer"));
    }
    input_pointer_obj_t *po = MP_OBJ_TO_PTR(ptr);
    return MP_OBJ_NEW_SMALL_INT(moy_input_ptr_apply(table_of(self_in)->t, &po->p, now_ms()));
}

// contacts(pointer, buf) -> n: the frame's contacts in the pointer's surface,
// each written into buf[i], a list of four kept by the caller: x, y, id,
// flags (C_EDGE, C_PRIMARY). Nothing is allocated.
static mp_obj_t table_contacts(mp_obj_t self_in, mp_obj_t ptr, mp_obj_t buf) {
    if (!mp_obj_is_type(ptr, &input_pointer_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("contacts: not a Pointer"));
    }
    size_t cap;
    mp_obj_t *rows;
    mp_obj_get_array(buf, &cap, &rows);
    moy_input_contact_t c[MOY_INPUT_CONTACTS];
    uint8_t n = moy_input_ptr_contacts(table_of(self_in)->t,
                                       &((input_pointer_obj_t *)MP_OBJ_TO_PTR(ptr))->p, c,
                                       cap < MOY_INPUT_CONTACTS ? (uint8_t)cap : MOY_INPUT_CONTACTS);
    for (uint8_t i = 0; i < n; i++) {
        size_t k;
        mp_obj_t *row;
        mp_obj_get_array(rows[i], &k, &row);
        if (k < 4) {
            mp_raise_ValueError(MP_ERROR_TEXT("contacts: a row of four"));
        }
        row[0] = MP_OBJ_NEW_SMALL_INT(c[i].x);
        row[1] = MP_OBJ_NEW_SMALL_INT(c[i].y);
        row[2] = mp_obj_new_int_from_uint(c[i].id);
        row[3] = MP_OBJ_NEW_SMALL_INT(c[i].flags);
    }
    return MP_OBJ_NEW_SMALL_INT(n);
}

// -- the pointer a cart sees ---------------------------------------------------------

static mp_obj_t attr_or(mp_obj_t o, qstr attr, mp_obj_t dflt) {
    mp_obj_t dest[2];
    mp_load_method_maybe(o, attr, dest);
    if (dest[0] == MP_OBJ_NULL) {
        return dflt;
    }
    return dest[1] == MP_OBJ_NULL ? dest[0] : mp_call_method_n_kw(0, 0, dest);
}

// pointer_state(inp, out) -> out, filled [x, y, P_*, 0]. A linked match has no
// pointer; liveness is the pointer's own; the game-space publication
// (`inp.game_pointer`, #39) wins the coordinates where the console makes one.
static mp_obj_t input_pointer_state(mp_obj_t inp, mp_obj_t out) {
    mp_obj_subscr(out, MP_OBJ_NEW_SMALL_INT(2), MP_OBJ_NEW_SMALL_INT(MOY_INPUT_P_NONE));
    if (mp_obj_is_true(attr_or(inp, MP_QSTR_netplay_live, mp_const_false))) {
        return out;
    }
    mp_obj_t p = attr_or(inp, MP_QSTR_pointer, mp_const_none);
    if (p == mp_const_none) {
        return out;
    }
    int x, y, st;
    if (mp_obj_is_type(p, &input_pointer_type)) {
        input_pointer_obj_t *po = MP_OBJ_TO_PTR(p);
        if (!moy_input_ptr_live(&po->p, now_ms())) {
            return out;
        }
        x = po->p.x;
        y = po->p.y;
        st = MOY_INPUT_P_LIVE | (po->p.down ? MOY_INPUT_P_HELD : 0)
             | (po->p.click ? MOY_INPUT_P_CLICK : 0);
    } else {
        mp_obj_t live[2];
        mp_load_method_maybe(p, MP_QSTR_live, live);
        if (live[0] != MP_OBJ_NULL && live[1] != MP_OBJ_NULL
            && !mp_obj_is_true(mp_call_method_n_kw(0, 0, live))) {
            return out;
        }
        x = mp_obj_get_int(attr_or(p, MP_QSTR_x, MP_OBJ_NEW_SMALL_INT(0)));
        y = mp_obj_get_int(attr_or(p, MP_QSTR_y, MP_OBJ_NEW_SMALL_INT(0)));
        st = MOY_INPUT_P_LIVE
             | (mp_obj_is_true(attr_or(p, MP_QSTR_down, mp_const_false)) ? MOY_INPUT_P_HELD : 0)
             | (mp_obj_is_true(attr_or(p, MP_QSTR_click, mp_const_false)) ? MOY_INPUT_P_CLICK : 0);
    }
    mp_obj_t gp = attr_or(inp, MP_QSTR_game_pointer, mp_const_none);
    if (gp != mp_const_none) {
        mp_obj_t gx = mp_obj_subscr(gp, MP_OBJ_NEW_SMALL_INT(0), MP_OBJ_SENTINEL);
        mp_obj_t gy = mp_obj_subscr(gp, MP_OBJ_NEW_SMALL_INT(1), MP_OBJ_SENTINEL);
        st = MOY_INPUT_P_LIVE
             | (mp_obj_is_true(mp_obj_subscr(gp, MP_OBJ_NEW_SMALL_INT(2), MP_OBJ_SENTINEL))
                ? MOY_INPUT_P_CLICK : 0);
        if (mp_obj_get_int(mp_obj_len(gp)) > 3
            && mp_obj_is_true(mp_obj_subscr(gp, MP_OBJ_NEW_SMALL_INT(3), MP_OBJ_SENTINEL))) {
            st |= MOY_INPUT_P_HELD;
        }
        mp_obj_subscr(out, MP_OBJ_NEW_SMALL_INT(0), gx);
        mp_obj_subscr(out, MP_OBJ_NEW_SMALL_INT(1), gy);
    } else {
        mp_obj_subscr(out, MP_OBJ_NEW_SMALL_INT(0), MP_OBJ_NEW_SMALL_INT(x));
        mp_obj_subscr(out, MP_OBJ_NEW_SMALL_INT(1), MP_OBJ_NEW_SMALL_INT(y));
    }
    mp_obj_subscr(out, MP_OBJ_NEW_SMALL_INT(2), MP_OBJ_NEW_SMALL_INT(st));
    mp_obj_subscr(out, MP_OBJ_NEW_SMALL_INT(3), MP_OBJ_NEW_SMALL_INT(0));
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_2(input_pointer_state_obj, input_pointer_state);

// slots_frame(state, rows, n, w, h): the frame's contacts into a cart's
// slots (moy_input.h, CART SLOTS). `state` is the reader's SLOT_WORDS int32
// (an array('i')); rows[i] is [x, y, id, flags] in the cart's canvas, as
// table.contacts writes them, the reader's C_OUT marked. Nothing is allocated.
static mp_obj_t input_slots_frame(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t st;
    mp_get_buffer_raise(a[0], &st, MP_BUFFER_RW);
    if (st.len < MOY_INPUT_SLOT_WORDS * sizeof(int32_t)) {
        mp_raise_ValueError(MP_ERROR_TEXT("slots_frame: state of SLOT_WORDS"));
    }
    size_t cap;
    mp_obj_t *rows;
    mp_obj_get_array(a[1], &cap, &rows);
    mp_int_t n = mp_obj_get_int(a[2]);
    if (n < 0 || (size_t)n > cap || n > (mp_int_t)MOY_INPUT_CONTACTS) {
        mp_raise_ValueError(MP_ERROR_TEXT("slots_frame: n"));
    }
    moy_input_contact_t c[MOY_INPUT_CONTACTS];
    for (mp_int_t i = 0; i < n; i++) {
        size_t k;
        mp_obj_t *row;
        mp_obj_get_array(rows[i], &k, &row);
        if (k < 4) {
            mp_raise_ValueError(MP_ERROR_TEXT("slots_frame: a row of four"));
        }
        c[i].x = (int32_t)mp_obj_get_int(row[0]);
        c[i].y = (int32_t)mp_obj_get_int(row[1]);
        c[i].id = (uint32_t)mp_obj_get_int_truncated(row[2]);
        c[i].flags = (uint8_t)mp_obj_get_int(row[3]);
    }
    moy_input_slots_frame((int32_t *)st.buf, c, (uint8_t)n, (int32_t)mp_obj_get_int(a[3]),
                          (int32_t)mp_obj_get_int(a[4]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(input_slots_frame_obj, 5, 5, input_slots_frame);

// slots_tick(state): a tick read the slots (moy_input.h, CART SLOTS).
static mp_obj_t input_slots_tick(mp_obj_t state) {
    mp_buffer_info_t st;
    mp_get_buffer_raise(state, &st, MP_BUFFER_RW);
    if (st.len < MOY_INPUT_SLOT_WORDS * sizeof(int32_t)) {
        mp_raise_ValueError(MP_ERROR_TEXT("slots_tick: state of SLOT_WORDS"));
    }
    moy_input_slots_tick((int32_t *)st.buf);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(input_slots_tick_obj, input_slots_tick);

// -- the board's drivers (moy_input_task.c) ------------------------------------------
//
// keyboard() -> Keyboard or None: the T-Deck's C3, writing the kernel table's
//   "kbd" source from the input task. set_game_mode(on) queues the mode flip.
// touch(w, h) -> Touch or None: the board's controller; poll() answers the
//   pointer sample the way every touch driver did, [x, y, press_edge] (one list,
//   the driver's own, rewritten by the next poll) or None, `fresh` beside it.
// trackball() -> Trackball or None: poll() -> [[up, down, left, right], click].
// kick(): one pass of the board's drivers, here or on the input task
//   (moy_input_task.c, MOY_INPUT_TASK); the frame's input stage calls it once.

#if MOY_INPUT_DRIVERS

static mp_obj_t stat_first_big(const moy_touchdev_t *d) {
    if (!d->fb_set) {
        return mp_const_none;
    }
    static const qstr PHASE[3] = {MP_QSTR_status, MP_QSTR_point, MP_QSTR_clear};
    mp_obj_t t[4] = {
        mp_obj_new_int_from_uint(d->fb_ms), MP_OBJ_NEW_QSTR(PHASE[d->fb_phase % 3]),
        d->fb_status < 0 ? mp_const_none : MP_OBJ_NEW_SMALL_INT(d->fb_status),
        mp_obj_new_int_from_uint(d->fb_n),
    };
    return mp_obj_new_tuple(4, t);
}

typedef struct {
    mp_obj_base_t base;
    moy_kbd_t *k;
} input_kbd_obj_t;

static mp_obj_t kbd_set_game_mode(mp_obj_t self_in, mp_obj_t on) {
    input_kbd_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_kbd_game_mode(o->k, mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(kbd_set_game_mode_obj, kbd_set_game_mode);

// decode(five_bytes) -> (held_mask, key): the matrix decode this image carries,
// for the on-glass suite (a matrix frame it names, decoded as a read would be).
static mp_obj_t kbd_decode(mp_obj_t self_in, mp_obj_t data) {
    (void)self_in;
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data, &bi, MP_BUFFER_READ);
    if (bi.len != 5) {
        mp_raise_ValueError(MP_ERROR_TEXT("five matrix bytes"));
    }
    uint32_t held;
    int32_t key;
    moy_kbd_decode_raw((const uint8_t *)bi.buf, &held, &key);
    mp_obj_t t[2] = {mp_obj_new_int_from_uint(held), MP_OBJ_NEW_SMALL_INT(key)};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(kbd_decode_obj, kbd_decode);

static const mp_rom_map_elem_t kbd_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_set_game_mode), MP_ROM_PTR(&kbd_set_game_mode_obj) },
    { MP_ROM_QSTR(MP_QSTR_decode), MP_ROM_PTR(&kbd_decode_obj) },
};
static MP_DEFINE_CONST_DICT(kbd_locals, kbd_locals_table);

static void kbd_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    moy_kbd_t *k = ((input_kbd_obj_t *)MP_OBJ_TO_PTR(self_in))->k;
    if (dest[0] == MP_OBJ_SENTINEL) {
        if (attr == MP_QSTR_RAW_GAME_MODE && dest[1] != MP_OBJ_NULL) {
            k->raw_game = mp_obj_is_true(dest[1]);
            dest[0] = MP_OBJ_NULL;
        }
        return;
    }
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    switch (attr) {
        case MP_QSTR_available: dest[0] = mp_obj_new_bool(k->available); break;
        case MP_QSTR_raw_mode: dest[0] = mp_obj_new_bool(k->raw_mode); break;
        case MP_QSTR_RAW_GAME_MODE: dest[0] = mp_obj_new_bool(k->raw_game); break;
        case MP_QSTR_raw_unsupported: dest[0] = mp_obj_new_bool(k->raw_unsupported); break;
        case MP_QSTR_stat_n: dest[0] = mp_obj_new_int_from_uint(k->stat_n); break;
        case MP_QSTR_stat_max_us: dest[0] = mp_obj_new_int_from_uint(k->stat_max_us); break;
        case MP_QSTR_stat_max_raw: dest[0] = mp_obj_new_bool(k->stat_max_raw); break;
        case MP_QSTR_stat_over5: dest[0] = mp_obj_new_int_from_uint(k->stat_over5); break;
        case MP_QSTR_stat_over20: dest[0] = mp_obj_new_int_from_uint(k->stat_over20); break;
        case MP_QSTR_stat_timeouts: dest[0] = mp_obj_new_int_from_uint(k->stat_timeouts); break;
        default: dest[1] = MP_OBJ_SENTINEL; break;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_kbd_type, MP_QSTR_Keyboard, MP_TYPE_FLAG_NONE,
    attr, kbd_attr,
    locals_dict, &kbd_locals
    );

static mp_obj_t input_keyboard(void) {
    moy_kbd_t *k;
    if (!moy_input_board_kbd(&k)) {
        return mp_const_none;
    }
    input_kbd_obj_t *o = mp_obj_malloc(input_kbd_obj_t, &input_kbd_type);
    o->k = k;
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_keyboard_obj, input_keyboard);

typedef struct {
    mp_obj_base_t base;
    moy_touchdev_t *d;
    uint32_t src;                   // the kernel table's "touch" source
    mp_obj_t out;                   // [x, y, edge], rewritten by every poll
} input_touch_obj_t;

// The frame's touch into the kernel table's "touch" source: the pointer's
// sample and the contact set.
static void touch_frame(input_touch_obj_t *o, moy_input_t *t, uint32_t now, moy_touch_pt_t *pt) {
    moy_touchdev_poll(o->d, now, pt);
    moy_input_point(t, o->src, pt->x, pt->y, pt->down, pt->edge, o->d->held.fresh);
    if (pt->cancel) {
        moy_input_point_cancel(t, o->src);
    }
    moy_input_contact_t c[MOY_TOUCH_CONTACTS];
    moy_input_contacts(t, o->src, c, moy_touch_contacts(&o->d->set, c));
}

static mp_obj_t touch_poll(mp_obj_t self_in) {
    input_touch_obj_t *o = MP_OBJ_TO_PTR(self_in);
    moy_touch_pt_t pt;
    touch_frame(o, moy_input_kernel(), now_ms(), &pt);
    if (!pt.down) {
        return mp_const_none;
    }
    mp_obj_list_t *l = MP_OBJ_TO_PTR(o->out);
    l->items[0] = MP_OBJ_NEW_SMALL_INT(pt.x);
    l->items[1] = MP_OBJ_NEW_SMALL_INT(pt.y);
    l->items[2] = mp_obj_new_bool(pt.edge);
    return o->out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(touch_poll_obj, touch_poll);

static const mp_rom_map_elem_t touch_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_poll), MP_ROM_PTR(&touch_poll_obj) },
};
static MP_DEFINE_CONST_DICT(touch_locals, touch_locals_table);

static int32_t *touch_knob(moy_touchdev_t *d, qstr attr) {
    switch (attr) {
        case MP_QSTR_w: return &d->map.w;
        case MP_QSTR_h: return &d->map.h;
        case MP_QSTR_raw_w: return &d->map.raw_w;
        case MP_QSTR_raw_h: return &d->map.raw_h;
        case MP_QSTR_raw_x0: return &d->map.raw_x0;
        case MP_QSTR_raw_y0: return &d->map.raw_y0;
        case MP_QSTR_edge_w: return &d->map.edge_w;
        case MP_QSTR_edge_h: return &d->map.edge_h;
        default: return NULL;
    }
}

static bool *touch_flag(moy_touchdev_t *d, qstr attr) {
    switch (attr) {
        case MP_QSTR_swap_xy: return &d->map.swap;
        case MP_QSTR_flip_x: return &d->map.flip_x;
        case MP_QSTR_flip_y: return &d->map.flip_y;
        default: return NULL;
    }
}

// `edges`, THE EDGES' bands (moy_touch.h): four edges, each a tuple of
// (bound, gain) pairs, x's low and high end then y's.
static mp_obj_t touch_edges_get(const moy_touch_map_t *m) {
    mp_obj_t e[4];
    for (int k = 0; k < 4; k++) {
        mp_obj_t b[MOY_TOUCH_EDGE_BANDS];
        size_t n = 0;
        while (n < MOY_TOUCH_EDGE_BANDS && m->edges[k].at[n]) {
            mp_obj_t pr[2] = {MP_OBJ_NEW_SMALL_INT(m->edges[k].at[n]),
                              MP_OBJ_NEW_SMALL_INT(m->edges[k].gain[n])};
            b[n++] = mp_obj_new_tuple(2, pr);
        }
        e[k] = mp_obj_new_tuple(n, b);
    }
    return mp_obj_new_tuple(4, e);
}

static void touch_edges_set(moy_touch_map_t *m, mp_obj_t v) {
    moy_touch_edge_t edges[4];
    memset(edges, 0, sizeof(edges));
    mp_obj_t *e, *b, *pr;
    mp_obj_get_array_fixed_n(v, 4, &e);
    for (int k = 0; k < 4; k++) {
        size_t n;
        mp_obj_get_array(e[k], &n, &b);
        if (n > MOY_TOUCH_EDGE_BANDS) {
            mp_raise_ValueError(MP_ERROR_TEXT("too many bands"));
        }
        for (size_t i = 0; i < n; i++) {
            mp_obj_get_array_fixed_n(b[i], 2, &pr);
            edges[k].at[i] = (uint16_t)mp_obj_get_int(pr[0]);
            edges[k].gain[i] = (uint16_t)mp_obj_get_int(pr[1]);
        }
    }
    memcpy(m->edges, edges, sizeof(edges));
}

static void touch_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    moy_touchdev_t *d = ((input_touch_obj_t *)MP_OBJ_TO_PTR(self_in))->d;
    int32_t *knob = touch_knob(d, attr);
    bool *flag = knob ? NULL : touch_flag(d, attr);
    if (dest[0] == MP_OBJ_SENTINEL) {
        if (dest[1] != MP_OBJ_NULL && attr == MP_QSTR_edges) {
            touch_edges_set(&d->map, dest[1]);
            dest[0] = MP_OBJ_NULL;
            return;
        }
        if (dest[1] != MP_OBJ_NULL && (knob || flag)) {
            if (knob) {
                *knob = mp_obj_get_int(dest[1]);
            } else {
                *flag = mp_obj_is_true(dest[1]);
            }
            dest[0] = MP_OBJ_NULL;
        }
        return;
    }
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    if (knob) {
        dest[0] = MP_OBJ_NEW_SMALL_INT(*knob);
        return;
    }
    if (flag) {
        dest[0] = mp_obj_new_bool(*flag);
        return;
    }
    switch (attr) {
        case MP_QSTR_edges: dest[0] = touch_edges_get(&d->map); break;
        case MP_QSTR_available: dest[0] = mp_obj_new_bool(d->available); break;
        case MP_QSTR_fresh: dest[0] = mp_obj_new_bool(d->held.fresh); break;
        case MP_QSTR_fingers: dest[0] = MP_OBJ_NEW_SMALL_INT(d->fingers); break;
        case MP_QSTR_max: dest[0] = MP_OBJ_NEW_SMALL_INT(d->set.max); break;
        case MP_QSTR_large: dest[0] = mp_obj_new_bool(d->set.large); break;
        case MP_QSTR_contacts: {
            // every contact, rejected ones too: (x, y, id, size, flags), the
            // size None where the chip reports none
            mp_obj_t l = mp_obj_new_list(0, NULL);
            for (uint8_t i = 0; i < d->set.n; i++) {
                const moy_touch_contact_t *c = &d->set.c[i];
                mp_obj_t t[5] = {
                    MP_OBJ_NEW_SMALL_INT(c->x), MP_OBJ_NEW_SMALL_INT(c->y),
                    mp_obj_new_int_from_uint(c->id),
                    c->size == MOY_TOUCH_SIZE_NONE ? mp_const_none : MP_OBJ_NEW_SMALL_INT(c->size),
                    MP_OBJ_NEW_SMALL_INT(c->flags),
                };
                mp_obj_list_append(l, mp_obj_new_tuple(5, t));
            }
            dest[0] = l;
            break;
        }
        case MP_QSTR_loaded: dest[0] = mp_obj_new_int_from_uint(d->loaded); break;
        case MP_QSTR_gsl_ms: dest[0] = mp_obj_new_int_from_uint(d->gsl_ms); break;
        case MP_QSTR_gsl_tries: dest[0] = MP_OBJ_NEW_SMALL_INT(d->gsl_tries); break;
        case MP_QSTR_gsl_werr: dest[0] = mp_obj_new_int_from_uint(d->gsl_werr); break;
        case MP_QSTR_gsl_sig:
            dest[0] = d->gsl_sig_read ? mp_obj_new_int_from_uint(d->gsl_sig) : mp_const_none;
            break;
        case MP_QSTR_addr: dest[0] = MP_OBJ_NEW_SMALL_INT(d->addr); break;
        case MP_QSTR_raw: {
            if (!d->has_raw) {
                dest[0] = mp_const_none;
            } else {
                mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(d->raw_x), MP_OBJ_NEW_SMALL_INT(d->raw_y)};
                dest[0] = mp_obj_new_tuple(2, t);
            }
            break;
        }
        case MP_QSTR_stat_n: dest[0] = mp_obj_new_int_from_uint(d->stat_n); break;
        case MP_QSTR_stat_max_us: dest[0] = mp_obj_new_int_from_uint(d->stat_max_us); break;
        case MP_QSTR_stat_over5: dest[0] = mp_obj_new_int_from_uint(d->stat_over5); break;
        case MP_QSTR_stat_over20: dest[0] = mp_obj_new_int_from_uint(d->stat_over20); break;
        case MP_QSTR_stat_skipped: dest[0] = mp_obj_new_int_from_uint(d->stat_skipped); break;
        case MP_QSTR_stat_int_edges: dest[0] = mp_obj_new_int_from_uint(d->int_count); break;
        case MP_QSTR_stat_first_big: dest[0] = stat_first_big(d); break;
        case MP_QSTR_gate: dest[0] = mp_obj_new_bool(d->gate); break;
        default: dest[1] = MP_OBJ_SENTINEL; break;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_touch_type, MP_QSTR_Touch, MP_TYPE_FLAG_NONE,
    attr, touch_attr,
    locals_dict, &touch_locals
    );

static mp_obj_t input_touch(mp_obj_t w, mp_obj_t h) {
    moy_touchdev_t *d;
    if (!moy_input_board_touch(&d, mp_obj_get_int(w), mp_obj_get_int(h))) {
        return mp_const_none;
    }
    uint32_t src;
    moy_input_t *t = moy_input_kernel();
    if (t == NULL || moy_input_source(t, "touch", 0, &src) != MOY_INPUT_OK) {
        return mp_const_none;
    }
    input_touch_obj_t *o = mp_obj_malloc(input_touch_obj_t, &input_touch_type);
    o->d = d;
    o->src = src;
    mp_obj_t items[3] = {MP_OBJ_NEW_SMALL_INT(0), MP_OBJ_NEW_SMALL_INT(0), mp_const_false};
    o->out = mp_obj_new_list(3, items);
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_2(input_touch_obj, input_touch);

typedef struct {
    mp_obj_base_t base;
    moy_ball_t *b;
    bool prev;                      // the click was down at the last poll
    mp_obj_t counts;                // [up, down, left, right]
    mp_obj_t out;                   // [counts, click]
} input_ball_obj_t;

static mp_obj_t ball_poll(mp_obj_t self_in) {
    input_ball_obj_t *o = MP_OBJ_TO_PTR(self_in);
    uint32_t c[4];
    bool down;
    moy_ball_t *b;
    moy_input_board_ball(&b, &down);
    moy_ball_take(o->b, c);
    mp_obj_list_t *l = MP_OBJ_TO_PTR(o->counts);
    for (int i = 0; i < 4; i++) {
        l->items[i] = MP_OBJ_NEW_SMALL_INT(c[i]);
    }
    mp_obj_list_t *out = MP_OBJ_TO_PTR(o->out);
    out->items[1] = mp_obj_new_bool(down && !o->prev);
    o->prev = down;
    return o->out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ball_poll_obj, ball_poll);

static const mp_rom_map_elem_t ball_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_poll), MP_ROM_PTR(&ball_poll_obj) },
};
static MP_DEFINE_CONST_DICT(ball_locals, ball_locals_table);

static void ball_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    (void)self_in;
    if (dest[0] == MP_OBJ_NULL && attr == MP_QSTR_available) {
        dest[0] = mp_const_true;
    } else if (dest[0] == MP_OBJ_NULL) {
        dest[1] = MP_OBJ_SENTINEL;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_ball_type, MP_QSTR_Trackball, MP_TYPE_FLAG_NONE,
    attr, ball_attr,
    locals_dict, &ball_locals
    );

static mp_obj_t input_trackball(void) {
    moy_ball_t *b;
    bool down;
    if (!moy_input_board_ball(&b, &down)) {
        return mp_const_none;
    }
    input_ball_obj_t *o = mp_obj_malloc(input_ball_obj_t, &input_ball_type);
    o->b = b;
    o->prev = down;
    mp_obj_t z[4] = {MP_OBJ_NEW_SMALL_INT(0), MP_OBJ_NEW_SMALL_INT(0), MP_OBJ_NEW_SMALL_INT(0),
                     MP_OBJ_NEW_SMALL_INT(0)};
    o->counts = mp_obj_new_list(4, z);
    mp_obj_t out[2] = {o->counts, mp_const_false};
    o->out = mp_obj_new_list(2, out);
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_trackball_obj, input_trackball);

// gamepad() -> the board's Faces bus, or None where it has none: the kernel's
//   driver (moy_face.c) on the input task, a Gamepad3 holding the kernel
//   table's "pad" source and a Keyboard3 its "kbd" source. Its attributes read
//   the driver: available (a Gamepad3 answers), keyboard (a Keyboard3 does),
//   raw (the Gamepad3's last byte), keys (the Keyboard3's keys down, as the
//   T-Deck's five matrix bytes), reads, errors, gate.
typedef struct {
    mp_obj_base_t base;
    moy_face_t *f;
} input_face_obj_t;

static void face_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    moy_face_t *f = ((input_face_obj_t *)MP_OBJ_TO_PTR(self_in))->f;
    switch (attr) {
        case MP_QSTR_available: dest[0] = mp_obj_new_bool(f->model == MOY_PAD3_MODEL); break;
        case MP_QSTR_keyboard: dest[0] = mp_obj_new_bool(f->model == MOY_KB3_MODEL); break;
        case MP_QSTR_raw: dest[0] = MP_OBJ_NEW_SMALL_INT(f->raw); break;
        case MP_QSTR_keys: dest[0] = mp_obj_new_bytes(f->kb.out, sizeof(f->kb.out)); break;
        case MP_QSTR_reads: dest[0] = mp_obj_new_int_from_uint(f->reads); break;
        case MP_QSTR_errors: dest[0] = mp_obj_new_int_from_uint(f->errors); break;
        case MP_QSTR_gate: dest[0] = mp_obj_new_bool(f->gate && !f->kb.ungated); break;
        default: break;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_face_type, MP_QSTR_Gamepad, MP_TYPE_FLAG_NONE,
    attr, face_attr
    );

static mp_obj_t input_gamepad(void) {
    moy_face_t *f;
    if (!moy_input_board_face(&f)) {
        return mp_const_none;
    }
    input_face_obj_t *o = mp_obj_malloc(input_face_obj_t, &input_face_type);
    o->f = f;
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_gamepad_obj, input_gamepad);

// ble() -> the BLE HID central, or None where the board takes no BLE: the
//   kernel's central (moy_ble_task.c over moy_hid.c), its paired peripherals'
//   links writing the kernel table's "ble" source. start() brings the radio
//   up; poll() takes the reports since the last frame into the source (before
//   begin_frame); the Settings panel's verbs are queued for NimBLE's host
//   task. `budget` is (links at once, peripherals paired), NimBLE's
//   configuration's on this board, and `links` how many are up.

typedef struct {
    mp_obj_base_t base;
    moy_hid_t *h;
} input_ble_obj_t;

static mp_obj_t ble_str_or_none(const char *s) {
    return s[0] ? mp_obj_new_str(s, strlen(s)) : mp_const_none;
}

static mp_obj_t ble_addr(const moy_hid_addr_t *a) {
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(a->type), mp_obj_new_bytes(a->a, 6)};
    return mp_obj_new_tuple(2, t);
}

static mp_obj_t ble_state(const moy_hid_t *h) {
    const char *s = MOY_HID_STATES[moy_hid_state(h)];
    return mp_obj_new_str(s, strlen(s));
}

static mp_obj_t ble_name(const moy_hid_t *h) {
    return ble_str_or_none(moy_hid_text(h, 0));
}

static moy_hid_t *ble_of(mp_obj_t self_in) {
    return ((input_ble_obj_t *)MP_OBJ_TO_PTR(self_in))->h;
}

static mp_obj_t ble_start(mp_obj_t self_in) {
    (void)self_in;
    return mp_obj_new_bool(moy_ble_start());
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_start_obj, ble_start);

static mp_obj_t ble_stop(mp_obj_t self_in) {
    (void)self_in;
    return mp_obj_new_bool(moy_ble_stop());
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_stop_obj, ble_stop);

static mp_obj_t ble_poll(mp_obj_t self_in) {
    moy_ble_frame(ble_of(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_poll_obj, ble_poll);

static mp_obj_t ble_status(mp_obj_t self_in) {
    moy_hid_t *h = ble_of(self_in);
    mp_obj_t t[3] = {ble_state(h), ble_name(h), mp_const_none};
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_status_obj, ble_status);

static mp_obj_t ble_settings_status(mp_obj_t self_in) {
    moy_hid_t *h = ble_of(self_in);
    moy_hid_addr_t first;
    bool paired = moy_hid_pref(h, &first);
    mp_obj_t t[5] = {
        mp_obj_new_bool(h->enabled), ble_state(h), ble_name(h),
        paired ? ble_addr(&first) : mp_const_none, ble_str_or_none(h->error),
    };
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_settings_status_obj, ble_settings_status);

// ((address, name, rssi, paired, connected), ...) in display order, the
// paired peripherals first; the address is opaque to the shell, which hands
// it back to connect_device and forget_device.
static mp_obj_t ble_settings_devices(mp_obj_t self_in) {
    moy_hid_t *h = ble_of(self_in);
    moy_hid_dev_t devs[MOY_HID_DEVICES];
    MOY_DRV_LOCK(&h->lock);
    uint8_t n = h->ndev;
    memcpy(devs, h->devs, sizeof(devs));
    MOY_DRV_UNLOCK(&h->lock);
    mp_obj_t rows[MOY_HID_DEVICES];
    for (uint8_t i = 0; i < n; i++) {
        moy_hid_dev_t *d = &devs[i];
        bool pref = false, conn = false;
        moy_hid_addr_t a;
        char name[MOY_HID_NAME];
        uint8_t link;
        for (uint8_t k = 0; moy_hid_peer(h, k, &a, name, &link); k++) {
            if (a.type == d->addr.type && memcmp(a.a, d->addr.a, 6) == 0) {
                pref = true;
                conn = link == MOY_HID_READY;
            }
        }
        mp_obj_t row[5] = {ble_addr(&d->addr), mp_obj_new_str(d->name, strlen(d->name)),
                           MP_OBJ_NEW_SMALL_INT(d->rssi), mp_obj_new_bool(pref),
                           mp_obj_new_bool(conn)};
        rows[i] = mp_obj_new_tuple(5, row);
    }
    return mp_obj_new_tuple(n, rows);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_settings_devices_obj, ble_settings_devices);

static mp_obj_t ble_set_enabled(mp_obj_t self_in, mp_obj_t on) {
    bool want = mp_obj_is_true(on);
    if (want && !moy_ble_up()) {
        ble_of(self_in)->enabled = true;
        moy_ble_verb(MOY_BLE_ENABLE, NULL);
        moy_ble_start();
    } else {
        moy_ble_verb(want ? MOY_BLE_ENABLE : MOY_BLE_DISABLE, NULL);
    }
    return mp_obj_new_bool(want);
}
static MP_DEFINE_CONST_FUN_OBJ_2(ble_set_enabled_obj, ble_set_enabled);

// pairing_page(on): Settings' pairing page opened or closed (moy_hid.h, THE MOVE)
static mp_obj_t ble_pairing_page(mp_obj_t self_in, mp_obj_t on) {
    (void)self_in;
    moy_ble_page(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(ble_pairing_page_obj, ble_pairing_page);

static mp_obj_t ble_discover(mp_obj_t self_in) {
    return mp_obj_new_bool(ble_of(self_in)->enabled && moy_ble_verb(MOY_BLE_DISCOVER, NULL));
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_discover_obj, ble_discover);

static mp_obj_t ble_connect_device(mp_obj_t self_in, mp_obj_t address) {
    moy_hid_t *h = ble_of(self_in);
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(address, &n, &items);
    if (n != 2) {
        return mp_const_false;
    }
    mp_buffer_info_t bi;
    mp_get_buffer_raise(items[1], &bi, MP_BUFFER_READ);
    if (bi.len != 6) {
        return mp_const_false;
    }
    moy_hid_addr_t a = {.type = (uint8_t)mp_obj_get_int(items[0])};
    memcpy(a.a, bi.buf, 6);
    bool known = false;
    MOY_DRV_LOCK(&h->lock);
    for (uint8_t i = 0; i < h->ndev; i++) {
        known = known || (h->devs[i].addr.type == a.type && memcmp(h->devs[i].addr.a, a.a, 6) == 0);
    }
    MOY_DRV_UNLOCK(&h->lock);
    return mp_obj_new_bool(known && moy_ble_verb(MOY_BLE_PICK, &a));
}
static MP_DEFINE_CONST_FUN_OBJ_2(ble_connect_device_obj, ble_connect_device);

static mp_obj_t ble_forget(mp_obj_t self_in) {
    (void)self_in;
    moy_ble_verb(MOY_BLE_FORGET, NULL);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_forget_obj, ble_forget);

// forget_device(address) -> whether it was paired: its link, its bond and
// its row go, the other peripherals stay.
static mp_obj_t ble_forget_device(mp_obj_t self_in, mp_obj_t address) {
    moy_hid_t *h = ble_of(self_in);
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(address, &n, &items);
    mp_buffer_info_t bi;
    if (n != 2 || !mp_get_buffer(items[1], &bi, MP_BUFFER_READ) || bi.len != 6) {
        return mp_const_false;
    }
    moy_hid_addr_t a = {.type = (uint8_t)mp_obj_get_int(items[0])};
    memcpy(a.a, bi.buf, 6);
    moy_hid_addr_t p;
    char name[MOY_HID_NAME];
    uint8_t link;
    bool paired = false;
    for (uint8_t k = 0; moy_hid_peer(h, k, &p, name, &link); k++) {
        paired = paired || (p.type == a.type && memcmp(p.a, a.a, 6) == 0);
    }
    return mp_obj_new_bool(paired && moy_ble_verb(MOY_BLE_FORGET_ONE, &a));
}
static MP_DEFINE_CONST_FUN_OBJ_2(ble_forget_device_obj, ble_forget_device);

static mp_obj_t ble_scan(mp_obj_t self_in) {
    moy_hid_t *h = ble_of(self_in);
    return mp_obj_new_bool(h->available && h->enabled && moy_ble_verb(MOY_BLE_SCAN, NULL));
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_scan_obj, ble_scan);

static mp_obj_t ble_set_player(mp_obj_t self_in, mp_obj_t slot) {
    moy_hid_set_player(ble_of(self_in), (int8_t)mp_obj_get_int(slot));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(ble_set_player_obj, ble_set_player);

// pad() -> whether a ready link is a pad (moy_hid_is_pad).
static mp_obj_t ble_pad(mp_obj_t self_in) {
    return mp_obj_new_bool(moy_hid_is_pad(ble_of(self_in)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_pad_obj, ble_pad);

// pads() -> the pads linked: bit k pad source k ("blepad", "blepad2"), bit 2
// a pad read into "ble" (moy_hid_pads).
static mp_obj_t ble_pads(mp_obj_t self_in) {
    return mp_obj_new_int_from_uint(moy_hid_pads(ble_of(self_in)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(ble_pads_obj, ble_pads);

// apply_mouse(pointer) -> True while a mouse is connected: its frame on the
// "ble" source (moy_hid_pointer). Before begin_frame, like poll().
static mp_obj_t ble_apply_mouse(mp_obj_t self_in, mp_obj_t ptr) {
    moy_hid_t *h = ble_of(self_in);
    if (!mp_obj_is_type(ptr, &input_pointer_type)) {
        moy_hidin_pointer(&h->in, false, h->table, h->src, NULL, now_ms());
        return mp_const_false;
    }
    return mp_obj_new_bool(moy_hid_pointer(h, &((input_pointer_obj_t *)MP_OBJ_TO_PTR(ptr))->p,
                                           now_ms()));
}
static MP_DEFINE_CONST_FUN_OBJ_2(ble_apply_mouse_obj, ble_apply_mouse);

// BLE reports carry text and make/break state: no mode to flip.
static mp_obj_t ble_set_game_mode(mp_obj_t self_in, mp_obj_t on) {
    (void)self_in;
    (void)on;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(ble_set_game_mode_obj, ble_set_game_mode);

static mp_obj_t ble_none_1(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    (void)args;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(ble_fast_status_obj, 1, 1, ble_none_1);

// The raw-notification trace is not carried: it declines.
static mp_obj_t ble_trace(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    (void)args;
    return mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(ble_trace_obj, 1, 2, ble_trace);

static const mp_rom_map_elem_t ble_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&ble_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&ble_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_poll), MP_ROM_PTR(&ble_poll_obj) },
    { MP_ROM_QSTR(MP_QSTR_apply_mouse), MP_ROM_PTR(&ble_apply_mouse_obj) },
    { MP_ROM_QSTR(MP_QSTR_status), MP_ROM_PTR(&ble_status_obj) },
    { MP_ROM_QSTR(MP_QSTR_settings_status), MP_ROM_PTR(&ble_settings_status_obj) },
    { MP_ROM_QSTR(MP_QSTR_settings_devices), MP_ROM_PTR(&ble_settings_devices_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_enabled), MP_ROM_PTR(&ble_set_enabled_obj) },
    { MP_ROM_QSTR(MP_QSTR_pairing_page), MP_ROM_PTR(&ble_pairing_page_obj) },
    { MP_ROM_QSTR(MP_QSTR_discover_devices), MP_ROM_PTR(&ble_discover_obj) },
    { MP_ROM_QSTR(MP_QSTR_connect_device), MP_ROM_PTR(&ble_connect_device_obj) },
    { MP_ROM_QSTR(MP_QSTR_forget), MP_ROM_PTR(&ble_forget_obj) },
    { MP_ROM_QSTR(MP_QSTR_forget_device), MP_ROM_PTR(&ble_forget_device_obj) },
    { MP_ROM_QSTR(MP_QSTR_scan), MP_ROM_PTR(&ble_scan_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_player), MP_ROM_PTR(&ble_set_player_obj) },
    { MP_ROM_QSTR(MP_QSTR_pad), MP_ROM_PTR(&ble_pad_obj) },
    { MP_ROM_QSTR(MP_QSTR_pads), MP_ROM_PTR(&ble_pads_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_game_mode), MP_ROM_PTR(&ble_set_game_mode_obj) },
    { MP_ROM_QSTR(MP_QSTR_fast_status), MP_ROM_PTR(&ble_fast_status_obj) },
    { MP_ROM_QSTR(MP_QSTR_trace), MP_ROM_PTR(&ble_trace_obj) },
};
static MP_DEFINE_CONST_DICT(ble_locals, ble_locals_table);

static void ble_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    moy_hid_t *h = ble_of(self_in);
    switch (attr) {
        case MP_QSTR_available: dest[0] = mp_obj_new_bool(h->available); break;
        case MP_QSTR_state: dest[0] = ble_state(h); break;
        case MP_QSTR_name: dest[0] = ble_name(h); break;
        case MP_QSTR_error: dest[0] = ble_str_or_none(h->error); break;
        case MP_QSTR_passkey: dest[0] = mp_const_none; break;
        case MP_QSTR_settings_capable: dest[0] = mp_const_true; break;
        case MP_QSTR_notify_count: dest[0] = mp_obj_new_int_from_uint(h->notify_count); break;
        case MP_QSTR_protocol: {
            int32_t p = moy_hid_int(h, 1);
            dest[0] = p == 1 ? MP_OBJ_NEW_QSTR(MP_QSTR_boot)
                      : p == 2 ? MP_OBJ_NEW_QSTR(MP_QSTR_report) : mp_const_none;
            break;
        }
        case MP_QSTR_conn_interval_ms: {
            int32_t itvl = moy_hid_int(h, 7);
            dest[0] = itvl ? mp_obj_new_float((mp_float_t)itvl * (mp_float_t)1.25) : mp_const_none;
            break;
        }
        case MP_QSTR_links: dest[0] = MP_OBJ_NEW_SMALL_INT(moy_hid_int(h, 8)); break;
        case MP_QSTR_budget: {
            mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(moy_hid_int(h, 9)),
                             MP_OBJ_NEW_SMALL_INT(moy_hid_int(h, 11))};
            dest[0] = mp_obj_new_tuple(2, t);
            break;
        }
        default: dest[1] = MP_OBJ_SENTINEL; break;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    input_ble_type, MP_QSTR_BleKeyboard, MP_TYPE_FLAG_NONE,
    attr, ble_attr,
    locals_dict, &ble_locals
    );

static mp_obj_t input_ble(void) {
    moy_hid_t *h = moy_ble_hid();
    if (h == NULL) {
        return mp_const_none;
    }
    mp_obj_t o = MP_STATE_VM(moy_input_ble_obj);
    if (o == MP_OBJ_NULL) {
        input_ble_obj_t *b = mp_obj_malloc(input_ble_obj_t, &input_ble_type);
        b->h = h;
        o = MP_OBJ_FROM_PTR(b);
        MP_STATE_VM(moy_input_ble_obj) = o;
    }
    return o;
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_ble_obj, input_ble);

MP_REGISTER_ROOT_POINTER(mp_obj_t moy_input_ble_obj);

#endif // MOY_INPUT_DRIVERS

// The VM service's soft reset re-initialises the heap but not the root
// pointers registered beside it: the wrappers above belonged to the last VM's
// heap, and the next VM builds its own.
void moy_input_vm_fresh(void) {
    MP_STATE_VM(moy_input_kernel_obj) = MP_OBJ_NULL;
    #if MOY_INPUT_DRIVERS
    MP_STATE_VM(moy_input_ble_obj) = MP_OBJ_NULL;
    #endif
    for (int i = 0; i < 4; i++) {
        MP_STATE_VM(moy_input_loop_objs)[i] = MP_OBJ_NULL;
    }
}

static mp_obj_t input_kick(void) {
    moy_input_board_kick();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_kick_obj, input_kick);

static mp_obj_t input_task_stack_free(void) {
    return mp_obj_new_int_from_uint(moy_input_board_stack_free());
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_task_stack_free_obj, input_task_stack_free);

// -- the kernel's frame (native/moy_kernel/moy_loop.c) ---------------------------------
//
// loop_bind(pointer, touch=None, ble=None, ball=None, kick_at_tail=False): the
// objects the loop's input stage reads, held as root pointers for the VM's
// life (the kernel keeps no VM object: native/moy_kernel/moy_kernel.h).
// The stage is one C pass a frame: the kick (at the head, or at the tail where
// the board's input task runs the kick's pass, as the frame paces), the BLE
// keyboard's reports and its mouse, the touch's sample, the merge, the
// trackball, the pointer's sample. The trackball's pulses and its click are
// the console's to spend (a caret's arrows, a surface's W A S D and Enter,
// else the cursor and its click): nav() hands them over, once.

MP_REGISTER_ROOT_POINTER(mp_obj_t moy_input_loop_objs[4]);

#define LOOP_PTR 0
#define LOOP_TOUCH 1
#define LOOP_BLE 2
#define LOOP_BALL 3

static bool s_kick_tail;
static int32_t s_nav[2];
static bool s_nav_click;
static uint32_t s_devch_src;
static bool s_devch;

// The dev channel's own source, made with the loop's input as the recovery
// floor makes its own: its ring is booked at the boot, never by the first
// gesture, whose take would drop the ledger's caches mid-frame.
static void devch_source(void) {
    moy_input_t *t = moy_input_kernel();
    if (t != NULL && !s_devch && moy_input_source(t, "devch", 0, &s_devch_src) == MOY_INPUT_OK) {
        s_devch = true;
    }
}

static mp_obj_t input_loop_bind(size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    enum { ARG_pointer, ARG_touch, ARG_ble, ARG_ball, ARG_kick_at_tail };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_pointer, MP_ARG_REQUIRED | MP_ARG_OBJ, {.u_obj = mp_const_none} },
        { MP_QSTR_touch, MP_ARG_OBJ, {.u_obj = mp_const_none} },
        { MP_QSTR_ble, MP_ARG_OBJ, {.u_obj = mp_const_none} },
        { MP_QSTR_ball, MP_ARG_OBJ, {.u_obj = mp_const_none} },
        { MP_QSTR_kick_at_tail, MP_ARG_BOOL, {.u_bool = false} },
    };
    mp_arg_val_t a[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args, pos, kw, MP_ARRAY_SIZE(allowed), allowed, a);
    if (!mp_obj_is_type(a[ARG_pointer].u_obj, &input_pointer_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("loop_bind: not a Pointer"));
    }
    mp_obj_t *o = MP_STATE_VM(moy_input_loop_objs);
    o[LOOP_PTR] = a[ARG_pointer].u_obj;
    #if MOY_INPUT_DRIVERS
    o[LOOP_TOUCH] = mp_obj_is_type(a[ARG_touch].u_obj, &input_touch_type) ? a[ARG_touch].u_obj : MP_OBJ_NULL;
    o[LOOP_BLE] = mp_obj_is_type(a[ARG_ble].u_obj, &input_ble_type) ? a[ARG_ble].u_obj : MP_OBJ_NULL;
    o[LOOP_BALL] = mp_obj_is_type(a[ARG_ball].u_obj, &input_ball_type) ? a[ARG_ball].u_obj : MP_OBJ_NULL;
    #else
    o[LOOP_TOUCH] = o[LOOP_BLE] = o[LOOP_BALL] = MP_OBJ_NULL;
    #endif
    s_kick_tail = a[ARG_kick_at_tail].u_bool;
    s_nav[0] = s_nav[1] = 0;
    s_nav_click = false;
    devch_source();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(input_loop_bind_obj, 1, input_loop_bind);

// nav() -> the trackball this frame as one small int: its pulses packed
// (dx * 4096 + dy, each biased by 2048) and its click's press as bit 24, 0
// when it neither moved nor clicked: the console's hook reads it with no
// allocation and spends it once. The click is also this frame's pointer
// click, which the console takes back where it spends it as Enter.
static mp_obj_t input_nav(void) {
    int32_t dx = s_nav[0], dy = s_nav[1];
    bool click = s_nav_click;
    s_nav[0] = s_nav[1] = 0;
    s_nav_click = false;
    if (!dx && !dy && !click) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    return MP_OBJ_NEW_SMALL_INT((click ? 1 << 24 : 0) + (dx + 2048) * 4096 + (dy + 2048));
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_nav_obj, input_nav);

// ball_coast() -> (coast, rate): the trackball's momentum as this build has it
// (moy_input.h's MOY_INPUT_BALL_COAST, a board's board.toml [input]).
static mp_obj_t input_ball_coast(void) {
    int32_t rate;
    int32_t c = moy_input_ball_coast(&rate);
    mp_obj_t pair[2] = { MP_OBJ_NEW_SMALL_INT(c), MP_OBJ_NEW_SMALL_INT(rate) };
    return mp_obj_new_tuple(2, pair);
}
static MP_DEFINE_CONST_FUN_OBJ_0(input_ball_coast_obj, input_ball_coast);

// While the VM is stopped (docs/history/kernel_cartpath_2026-10.md section 5.3) the
// loop's objects went with it: the kernel's table alone, its board drivers
// kicked and its frame begun, which is every source a stopped run reads (the
// keys and the buttons the board's input task writes into it).
#include "moy_loop.h"
#pragma weak moy_loop_vm

// The USB host's console input (native/moy_usb/moy_usb.h), weak: an image
// without the USB host has none.
moy_hidin_t *moy_usb_hidin(void);
uint32_t moy_usb_hidin_source(void);
uint32_t moy_usb_hidin_mice(void);
void moy_usb_hidin_taken(void);
moy_hidin_t *moy_usb_pad(int k, uint32_t *src);
#pragma weak moy_usb_hidin
#pragma weak moy_usb_pad
#pragma weak moy_usb_hidin_source
#pragma weak moy_usb_hidin_mice
#pragma weak moy_usb_hidin_taken

// THE POINTER AHEAD (moy_input.h): moy_hidin_ahead over the mice the loop
// takes from -- the USB host's (moy_usb_hidin, the kernel's) and the BLE
// mouse's (`s_ahead_ble`, the kernel's moy_hid, named while the loop binds
// it) -- against the loop's pointer stage, which takes their motion and
// moves the pointer between two steps of `s_ahead_seq` (odd while it runs).
static uint32_t s_ahead_seq;
#if MOY_INPUT_DRIVERS
static moy_hidin_t *s_ahead_ble;
#endif

bool moy_input_pointer_ahead(mp_obj_t o, int32_t *x, int32_t *y, bool *shown) {
    const moy_input_ptr_t *p = moy_input_pointer_ptr(o);
    if (p == NULL) {
        return false;
    }
    uint32_t seq = __atomic_load_n(&s_ahead_seq, __ATOMIC_ACQUIRE);
    if (seq & 1u) {
        return false;
    }
    #if MOY_INPUT_DRIVERS
    moy_hidin_t *in[2] = { moy_usb_hidin != NULL ? moy_usb_hidin() : NULL,
                           __atomic_load_n(&s_ahead_ble, __ATOMIC_ACQUIRE) };
    moy_hidin_ahead(in, 2, p, x, y, shown);
    #else
    moy_hidin_ahead(NULL, 0, p, x, y, shown);
    #endif
    __atomic_thread_fence(__ATOMIC_ACQUIRE);
    return __atomic_load_n(&s_ahead_seq, __ATOMIC_RELAXED) == seq;
}

static void loop_inputs_down(uint32_t now, bool *active) {
    moy_input_t *t = moy_input_kernel();
    if (t == NULL) {
        return;
    }
    if (!s_kick_tail) {
        moy_input_board_kick();
    }
    moy_input_begin_frame(t, now);
    uint32_t h, pr;
    moy_input_masks(t, MOY_INPUT_UNION, &h, &pr);
    *active = h != 0 || moy_input_key_event(t) != 0;
}

void moy_input_loop_inputs(uint32_t now_unused, bool *click, bool *active) {
    (void)now_unused;
    *click = false;
    *active = false;
    mp_obj_t *o = MP_STATE_VM(moy_input_loop_objs);
    if (o[LOOP_PTR] == MP_OBJ_NULL) {
        if (moy_loop_vm != NULL && !moy_loop_vm()) {
            loop_inputs_down(now_ms(), active);
        }
        return;
    }
    moy_input_ptr_t *p = &((input_pointer_obj_t *)MP_OBJ_TO_PTR(o[LOOP_PTR]))->p;
    moy_input_t *t = moy_input_kernel();
    uint32_t now = now_ms();
    if (!s_kick_tail) {
        moy_input_board_kick();
    }
    __atomic_add_fetch(&s_ahead_seq, 1u, __ATOMIC_ACQ_REL);
    #if MOY_INPUT_DRIVERS
    moy_hidin_t *ble = NULL;
    if (o[LOOP_BLE] != MP_OBJ_NULL) {
        moy_hid_t *h = ((input_ble_obj_t *)MP_OBJ_TO_PTR(o[LOOP_BLE]))->h;
        moy_ble_frame(h);
        moy_hid_pointer(h, p, now);
        ble = &h->in;
    }
    __atomic_store_n(&s_ahead_ble, ble, __ATOMIC_RELEASE);
    // The USB host's keyboards and mice (native/moy_usb), where the image
    // has it and the console's input over it is on.
    moy_hidin_t *usb = moy_usb_hidin != NULL ? moy_usb_hidin() : NULL;
    if (usb != NULL) {
        uint32_t src = moy_usb_hidin_source();
        moy_hidin_frame(usb, t, src);
        moy_hidin_pointer(usb, moy_usb_hidin_mice() > 0, t, src, p, now);
        moy_usb_hidin_taken();
        // and its pads, each its own source (moy_usb.h's A PAD)
        moy_hidin_t *pad;
        for (int k = 0; (pad = moy_usb_pad(k, &src)) != NULL; k++) {
            moy_hidin_frame(pad, t, src);
        }
    }
    if (o[LOOP_TOUCH] != MP_OBJ_NULL) {
        moy_touch_pt_t pt;
        touch_frame(MP_OBJ_TO_PTR(o[LOOP_TOUCH]), t, now, &pt);
    }
    #endif
    moy_input_begin_frame(t, now);
    bool ball_click = false;
    #if MOY_INPUT_DRIVERS
    if (o[LOOP_BALL] != MP_OBJ_NULL) {
        input_ball_obj_t *bo = MP_OBJ_TO_PTR(o[LOOP_BALL]);
        uint32_t c[4];
        bool down;
        moy_ball_t *bb;
        moy_input_board_ball(&bb, &down);
        moy_ball_take(bo->b, c);
        ball_click = down && !bo->prev;
        bo->prev = down;
        s_nav_click |= ball_click;
        s_nav[0] += (int32_t)c[3] - (int32_t)c[2];      // right - left
        s_nav[1] += (int32_t)c[1] - (int32_t)c[0];      // down - up
    }
    #endif
    int f = moy_input_ptr_apply(t, p, now);
    __atomic_add_fetch(&s_ahead_seq, 1u, __ATOMIC_ACQ_REL);
    uint32_t h, pr;
    moy_input_masks(t, MOY_INPUT_UNION, &h, &pr);
    *click = ball_click || (f & MOY_INPUT_P_CLICK) != 0;
    *active = (f & MOY_INPUT_P_HELD) != 0 || h != 0 || moy_input_key_event(t) != 0
              || s_nav[0] || s_nav[1] || *click;
}

void moy_input_loop_pointer(uint32_t now_unused, bool click, bool swallow) {
    (void)now_unused;
    mp_obj_t ptr = MP_STATE_VM(moy_input_loop_objs)[LOOP_PTR];
    if (ptr == MP_OBJ_NULL) {
        return;
    }
    moy_input_ptr_t *p = &((input_pointer_obj_t *)MP_OBJ_TO_PTR(ptr))->p;
    if (swallow) {
        p->down = false;
    }
    if (!click) {
        s_nav_click = false;        // a click the idle ladder swallowed is no one's
    }
    p->click = click;
    moy_input_ptr_tick(p, now_ms());
}

// A dev-channel gesture's sample into the channel's own source.
void moy_input_loop_point(int32_t x, int32_t y, bool down, bool edge) {
    moy_input_t *t = moy_input_kernel();
    if (t == NULL) {
        return;
    }
    devch_source();
    if (s_devch) {
        moy_input_point(t, s_devch_src, x, y, down, edge, true);
    }
}

void moy_input_loop_tail(void) {
    if (s_kick_tail) {
        moy_input_board_kick();
    }
}

// -- the module ----------------------------------------------------------------------

// event(code, mods=0) -> the key event of `code` typed with `mods` held
static mp_obj_t input_event(size_t n_args, const mp_obj_t *a) {
    mp_int_t mods = n_args > 1 ? mp_obj_get_int(a[1]) : 0;
    return MP_OBJ_NEW_SMALL_INT(MOY_INPUT_EVENT(mp_obj_get_int(a[0]), mods));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(input_event_obj, 1, 2, input_event);

static const mp_rom_map_elem_t moy_input_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_input) },
    { MP_ROM_QSTR(MP_QSTR_NAMES), MP_ROM_PTR(&names_obj) },
    { MP_ROM_QSTR(MP_QSTR_HOST_NAMES), MP_ROM_PTR(&host_names_obj) },
    { MP_ROM_QSTR(MP_QSTR_InputTable), MP_ROM_PTR(&input_table_type) },
    { MP_ROM_QSTR(MP_QSTR_HostInputTable), MP_ROM_PTR(&host_table_type) },
    { MP_ROM_QSTR(MP_QSTR_InputSource), MP_ROM_PTR(&input_source_type) },
    { MP_ROM_QSTR(MP_QSTR_Pointer), MP_ROM_PTR(&input_pointer_type) },
    { MP_ROM_QSTR(MP_QSTR_kernel), MP_ROM_PTR(&input_kernel_obj) },
    #ifdef MOY_ON_BOARD
    { MP_ROM_QSTR(MP_QSTR_edge), MP_ROM_PTR(&input_edge_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_pointer_state), MP_ROM_PTR(&input_pointer_state_obj) },
    { MP_ROM_QSTR(MP_QSTR_slots_frame), MP_ROM_PTR(&input_slots_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_slots_tick), MP_ROM_PTR(&input_slots_tick_obj) },
    #if MOY_INPUT_DRIVERS
    { MP_ROM_QSTR(MP_QSTR_keyboard), MP_ROM_PTR(&input_keyboard_obj) },
    { MP_ROM_QSTR(MP_QSTR_touch), MP_ROM_PTR(&input_touch_obj) },
    { MP_ROM_QSTR(MP_QSTR_trackball), MP_ROM_PTR(&input_trackball_obj) },
    { MP_ROM_QSTR(MP_QSTR_gamepad), MP_ROM_PTR(&input_gamepad_obj) },
    { MP_ROM_QSTR(MP_QSTR_ble), MP_ROM_PTR(&input_ble_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_kick), MP_ROM_PTR(&input_kick_obj) },
    { MP_ROM_QSTR(MP_QSTR_task_stack_free), MP_ROM_PTR(&input_task_stack_free_obj) },
    { MP_ROM_QSTR(MP_QSTR_loop_bind), MP_ROM_PTR(&input_loop_bind_obj) },
    { MP_ROM_QSTR(MP_QSTR_nav), MP_ROM_PTR(&input_nav_obj) },
    { MP_ROM_QSTR(MP_QSTR_ball_coast), MP_ROM_PTR(&input_ball_coast_obj) },
    MOY_FACE_MOY_INPUT_ROWS
    { MP_ROM_QSTR(MP_QSTR_event), MP_ROM_PTR(&input_event_obj) },
};
static MP_DEFINE_CONST_DICT(moy_input_globals, moy_input_globals_table);

const mp_obj_module_t moy_input_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_input_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_input, moy_input_module);
