// moy_spine's MicroPython binding: the kernel's spine (moy_htab.h, moy_route.h,
// moy_settings.h) as the module runtime/moy_spine.py is, name for name -- Table,
// AppRegistry, BackStack, Returns, Settings, StaleHandle and the
// constants. The same binding serves the interface suite and the spine trace;
// which build takes it is MOY_SPINE_IMPL (tools/native_check.py's header).
//
// It registers EXTENSIBLE, so a moy_spine.py on the import path wins over it. A
// build that takes the native module stages no such file
// (tools/board_config.py), and the desktop MicroPython's suites reach this one
// by importing it with the path emptied (tests/test_moy_spine_twins.py).
//
// Every table, record and row the components keep is allocated by spine_alloc:
// PSRAM on a board (native/moy_kernel/moy_kernel.h: kernel data is
// MALLOC_CAP_SPIRAM unless it is latency-bound), malloc elsewhere. What a
// component hands Python is a small int, a str or a list of them, but for the
// settings file's whole text, which crosses as a read-only memoryview over C
// memory (Settings.file_view); a kind is an
// interned str (a qstr, made once per kind), so top(), has() and index() on the
// frame path allocate nothing. An object a constructor made frees its C state in
// __del__, so the collector reclaims what the Python twin's garbage would. The
// console's registry, back-stack and return records are not those:
// kernel() hands it views of the kernel's own tables (moy_route.h's
// moy_spine_kernel), whose finalisers free nothing, so a VM stop's sweep leaves
// the routes for the next VM.
//
// A handle is an int; one outside 1 .. 2**30 - 1 names no row. A Table keeps its
// rows' objects in a gc array beside the C table (a row of the C table is empty:
// the objects must stay visible to the collector).

#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/binary.h"
#include "py/objarray.h"
#include "py/objexcept.h"
#include "py/objlist.h"
#include "py/objstr.h"
#include "py/objtuple.h"
#include "py/qstr.h"
#include "py/objmodule.h"
#include "py/runtime.h"

#include "moy_console.h"
#include "moy_kmem.h"

#include "moy_htab.h"
#include "moy_ledger.h"
#include "moy_route.h"
#include "moy_settings.h"

// -- the allocator -------------------------------------------------------------

// The region (moy_kmem.h) whatever the size, zeroed: the components' tables,
// the settings rows are the console's for the boot, and
// made at any time in it (a row's table grows when a cart's install adds a
// record). A board with no PSRAM at all takes the default heap; one whose
// PSRAM is merely full refuses, rather than spend internal SRAM.
static void *spine_alloc(size_t n) {
    return moy_kalloc(n ? n : 1u, MOY_LIFE_BOARD,
                      MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
}

static void spine_release(void *p, size_t n) {
    (void)n;
    moy_kfree(p);
}

static const moy_htab_mem_t spine_mem = { spine_alloc, spine_release };

// The allocator kernel state takes (native/moy_app's binding makes its state
// from it too).
const moy_htab_mem_t *moy_spine_mem(void) {
    return &spine_mem;
}

// -- errors and arguments --------------------------------------------------------

static MP_NORETURN void no_memory(void) {
    mp_raise_type(&mp_type_MemoryError);
}

static const char *str_arg(mp_obj_t o, size_t *len, mp_rom_error_text_t why) {
    if (!mp_obj_is_str(o)) {
        mp_raise_TypeError(why);
    }
    return mp_obj_str_get_data(o, len);
}

static mp_obj_t bool_obj(int v) {
    return mp_obj_new_bool(v != 0);
}

// The tables of the console's windows, to the end of Returns.
#ifdef MOY_CONSOLE
static MP_DEFINE_CONST_OBJ_TYPE(
    stale_type, MP_QSTR_StaleHandle, MP_TYPE_FLAG_NONE,
    make_new, mp_obj_exception_make_new,
    print, mp_obj_exception_print,
    attr, mp_obj_exception_attr,
    parent, &mp_type_ValueError
    );

static MP_NORETURN void stale(const char *name, uint32_t h) {
    mp_raise_msg_varg(&stale_type, MP_ERROR_TEXT("stale %s handle %d"), name,
                      (int)h);
}

static MP_NORETURN void no_space(void) {
    mp_raise_OSError(MP_ENOSPC);
}

static MP_NORETURN void raise_alloc(int rc) {
    if (rc == MOY_HTAB_FULL) {
        no_space();
    }
    no_memory();
}

// The handle an int names, 0 for an int no row can have, TypeError for anything
// else. A bool is the int it is, as it is to the Python twin.
static bool handle_of(mp_obj_t h, uint32_t *out) {
    if (mp_obj_is_small_int(h)) {
        mp_int_t v = MP_OBJ_SMALL_INT_VALUE(h);
        *out = (v > 0 && v < ((mp_int_t)1 << 30)) ? (uint32_t)v : 0u;
        return true;
    }
    if (mp_obj_is_bool(h)) {
        *out = h == mp_const_true ? 1u : 0u;
        return true;
    }
    if (mp_obj_is_int(h)) {
        *out = 0u;
        return true;
    }
    return false;
}

static uint32_t handle_arg(mp_obj_t h) {
    uint32_t v;
    if (!handle_of(h, &v)) {
        mp_raise_TypeError(MP_ERROR_TEXT("a handle is an int"));
    }
    return v;
}

// A kind: a str of 1 .. MOY_ID_MAX bytes.
static const char *kind_arg(mp_obj_t o, size_t *len) {
    const char *s = str_arg(o, len, MP_ERROR_TEXT("a kind is a str"));
    if (*len < 1u || *len > MOY_ID_MAX) {
        mp_raise_ValueError(MP_ERROR_TEXT("a kind is 1..15 bytes"));
    }
    return s;
}

// The qstr each kind was last made into: the back-stack is read several times
// a frame (`top`, `kinds`), and a kind is found in the qstr pools once, not on
// every read. An entry is checked against the pools before it is used, so one
// a VM restart left behind is looked up again, never trusted.
#define KIND_QS 8
static struct {
    qstr q;
    uint8_t len;
    char s[MOY_ID_MAX];
} s_kq[KIND_QS];
static uint8_t s_kq_next;

static mp_obj_t kind_obj(const moy_kind_t *k) {
    const qstr_pool_t *pool = MP_STATE_VM(last_pool);
    size_t total = pool->total_prev_len + pool->len;
    for (int i = 0; i < KIND_QS; i++) {
        if (s_kq[i].len == k->len && s_kq[i].q != MP_QSTRnull && s_kq[i].q < total
                && memcmp(s_kq[i].s, k->s, k->len) == 0) {
            size_t n;
            const byte *d = qstr_data(s_kq[i].q, &n);
            if (n == k->len && memcmp(d, k->s, n) == 0) {
                return MP_OBJ_NEW_QSTR(s_kq[i].q);
            }
        }
    }
    qstr q = qstr_from_strn(k->s, k->len);
    int i = s_kq_next++ % KIND_QS;
    s_kq[i].q = q;
    s_kq[i].len = k->len;
    memcpy(s_kq[i].s, k->s, k->len);
    return MP_OBJ_NEW_QSTR(q);
}

static mp_obj_t kind_or_none(const moy_kind_t *k) {
    return k == NULL ? mp_const_none : kind_obj(k);
}

// -- Table -----------------------------------------------------------------------

typedef struct {
    mp_obj_base_t base;
    moy_htab_t *t;
    mp_obj_t name;
    mp_obj_t *rows;         // one object per slot
} table_obj_t;

static const mp_obj_type_t table_type;

static table_obj_t *table_of(mp_obj_t self) {
    return MP_OBJ_TO_PTR(self);
}

static const char *table_name(const table_obj_t *self) {
    return mp_obj_str_get_str(self->name);
}

static mp_obj_t table_make_new(const mp_obj_type_t *type, size_t n_args,
                               size_t n_kw, const mp_obj_t *all_args) {
    enum { ARG_kind, ARG_name, ARG_slots };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_kind, MP_ARG_REQUIRED | MP_ARG_INT, { .u_int = 0 } },
        { MP_QSTR_name, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_slots, MP_ARG_INT, { .u_int = MOY_HTAB_SLOTS } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed),
                              allowed, args);
    if (!mp_obj_is_str(args[ARG_name].u_obj)) {
        mp_raise_TypeError(MP_ERROR_TEXT("a table name is a str"));
    }
    mp_int_t kind = args[ARG_kind].u_int, slots = args[ARG_slots].u_int;
    if (kind < 1 || kind > 15 || slots < 1 || slots > (mp_int_t)MOY_HTAB_SLOTS) {
        mp_raise_ValueError(MP_ERROR_TEXT("table kind 1..15, slots 1..256"));
    }
    table_obj_t *o = mp_obj_malloc_with_finaliser(table_obj_t, type);
    o->name = args[ARG_name].u_obj;
    o->t = moy_htab_new(&spine_mem, (uint8_t)kind, (uint32_t)slots, 0u);
    if (o->t == NULL) {
        no_memory();
    }
    o->rows = m_new0(mp_obj_t, slots);
    return MP_OBJ_FROM_PTR(o);
}

static uint32_t table_slot(table_obj_t *self, mp_obj_t h) {
    uint32_t v = handle_arg(h);
    uint32_t s = moy_htab_slot_of(self->t, v);
    if (s == MOY_HTAB_NOSLOT) {
        stale(table_name(self), v);
    }
    return s;
}

static mp_obj_t table_new(mp_obj_t self_in, mp_obj_t row) {
    table_obj_t *self = table_of(self_in);
    uint32_t h;
    void *unused;
    int rc = moy_htab_add(self->t, &h, &unused);
    if (rc != MOY_HTAB_OK) {
        raise_alloc(rc);
    }
    self->rows[h & self->t->slot_mask] = row;
    return MP_OBJ_NEW_SMALL_INT(h);
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_new_obj, table_new);

static mp_obj_t table_get(mp_obj_t self_in, mp_obj_t h) {
    table_obj_t *self = table_of(self_in);
    return self->rows[table_slot(self, h)];
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_get_obj, table_get);

static mp_obj_t table_put(mp_obj_t self_in, mp_obj_t h, mp_obj_t row) {
    table_obj_t *self = table_of(self_in);
    self->rows[table_slot(self, h)] = row;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(table_put_obj, table_put);

static mp_obj_t table_valid(mp_obj_t self_in, mp_obj_t h) {
    uint32_t v;
    return bool_obj(handle_of(h, &v)
                    && moy_htab_slot_of(table_of(self_in)->t, v) != MOY_HTAB_NOSLOT);
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_valid_obj, table_valid);

static mp_obj_t table_release(mp_obj_t self_in, mp_obj_t h) {
    table_obj_t *self = table_of(self_in);
    uint32_t s = table_slot(self, h);
    mp_obj_t row = self->rows[s];
    self->rows[s] = MP_OBJ_NULL;
    moy_htab_release(self->t, moy_htab_handle(self->t, s));
    return row;
}
static MP_DEFINE_CONST_FUN_OBJ_2(table_release_obj, table_release);

static mp_obj_t table_handles(mp_obj_t self_in) {
    moy_htab_t *t = table_of(self_in)->t;
    mp_obj_list_t *out = MP_OBJ_TO_PTR(mp_obj_new_list(moy_htab_count(t), NULL));
    size_t k = 0;
    for (uint32_t s = 0, n = moy_htab_slots(t); s < n && k < out->len; s++) {
        if (moy_htab_live(t, s)) {
            out->items[k++] = MP_OBJ_NEW_SMALL_INT(moy_htab_handle(t, s));
        }
    }
    return MP_OBJ_FROM_PTR(out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_handles_obj, table_handles);

static mp_obj_t table_count(mp_obj_t self_in) {
    return MP_OBJ_NEW_SMALL_INT(moy_htab_count(table_of(self_in)->t));
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_count_obj, table_count);

static mp_obj_t table_del(mp_obj_t self_in) {
    table_obj_t *self = table_of(self_in);
    moy_htab_free(self->t);
    self->t = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(table_del_obj, table_del);

static const mp_rom_map_elem_t table_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_new), MP_ROM_PTR(&table_new_obj) },
    { MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&table_get_obj) },
    { MP_ROM_QSTR(MP_QSTR_put), MP_ROM_PTR(&table_put_obj) },
    { MP_ROM_QSTR(MP_QSTR_valid), MP_ROM_PTR(&table_valid_obj) },
    { MP_ROM_QSTR(MP_QSTR_release), MP_ROM_PTR(&table_release_obj) },
    { MP_ROM_QSTR(MP_QSTR_handles), MP_ROM_PTR(&table_handles_obj) },
    { MP_ROM_QSTR(MP_QSTR_count), MP_ROM_PTR(&table_count_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&table_del_obj) },
};
static MP_DEFINE_CONST_DICT(table_locals, table_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    table_type, MP_QSTR_Table, MP_TYPE_FLAG_NONE,
    make_new, table_make_new,
    locals_dict, &table_locals
    );

// -- AppRegistry -------------------------------------------------------------------

typedef struct {
    mp_obj_base_t base;
    moy_apps_t *a;
    bool own;               // false: a view of the kernel's table
} apps_obj_t;

static const mp_obj_type_t apps_type;

static moy_apps_t *apps_of(mp_obj_t self) {
    return ((apps_obj_t *)MP_OBJ_TO_PTR(self))->a;
}

static mp_obj_t apps_make_new(const mp_obj_type_t *type, size_t n_args,
                              size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 0, false);
    apps_obj_t *o = mp_obj_malloc_with_finaliser(apps_obj_t, type);
    o->a = moy_apps_new(&spine_mem);
    if (o->a == NULL) {
        no_memory();
    }
    o->own = true;
    return MP_OBJ_FROM_PTR(o);
}

static const moy_app_t *app_row(mp_obj_t self, mp_obj_t h) {
    uint32_t v = handle_arg(h);
    const moy_app_t *app;
    if (moy_apps_get(apps_of(self), v, &app) != MOY_ROUTE_OK) {
        stale("app", v);
    }
    return app;
}

// An int that fits 32 bits, ValueError for one that does not (the compare is
// made on the objects: a long int is no machine word on the boards' VM).
static int32_t int32_arg(mp_obj_t o) {
    if (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_LESS, o, mp_obj_new_int(INT32_MIN)))
        || mp_obj_is_true(mp_binary_op(MP_BINARY_OP_MORE, o, mp_obj_new_int(INT32_MAX)))) {
        mp_raise_ValueError(MP_ERROR_TEXT("min_size must fit 32 bits"));
    }
    return (int32_t)mp_obj_get_int(o);
}

static mp_obj_t apps_register(size_t n_args, const mp_obj_t *pos_args,
                              mp_map_t *kw_args) {
    enum { ARG_app_id, ARG_title, ARG_min_size };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_app_id, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_title, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_min_size, MP_ARG_OBJ, { .u_obj = mp_const_none } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args - 1, pos_args + 1, kw_args, MP_ARRAY_SIZE(allowed),
                     allowed, args);
    moy_apps_t *a = apps_of(pos_args[0]);
    size_t id_len;
    const char *id = kind_arg(args[ARG_app_id].u_obj, &id_len);
    if (moy_apps_find(a, id, id_len)) {
        mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("duplicate app id: %s"),
                          id);
    }
    int has_min = 0;
    int32_t w = 0, h = 0;
    mp_obj_t size = args[ARG_min_size].u_obj;
    if (size != mp_const_none) {
        mp_obj_t *items;
        mp_obj_get_array_fixed_n(size, 2, &items);
        w = int32_arg(items[0]);
        h = int32_arg(items[1]);
        has_min = 1;
    }
    mp_obj_t title = args[ARG_title].u_obj;
    if (!mp_obj_is_str(title)) {
        title = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_str), title);
    }
    size_t title_len;
    const char *t = mp_obj_str_get_data(title, &title_len);
    uint32_t handle;
    int rc = moy_apps_register(a, id, id_len, t, title_len, has_min, w, h, &handle);
    if (rc != MOY_ROUTE_OK) {
        raise_alloc(rc);
    }
    return MP_OBJ_NEW_SMALL_INT(handle);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(apps_register_obj, 3, apps_register);

static mp_obj_t apps_find(mp_obj_t self, mp_obj_t app_id) {
    size_t n;
    const char *s = str_arg(app_id, &n, MP_ERROR_TEXT("an app id is a str"));
    return MP_OBJ_NEW_SMALL_INT(moy_apps_find(apps_of(self), s, n));
}
static MP_DEFINE_CONST_FUN_OBJ_2(apps_find_obj, apps_find);

static mp_obj_t apps_app_id(mp_obj_t self, mp_obj_t h) {
    return kind_obj(&app_row(self, h)->id);
}
static MP_DEFINE_CONST_FUN_OBJ_2(apps_app_id_obj, apps_app_id);

// The qstr each app title was last made into: the WM reads a window's title
// every frame it draws its strip, and a title is found in the qstr pools once,
// not made again as a str each read. Checked against the pools before use,
// as `kind_obj`'s are.
#define TITLE_QS 16
static qstr s_tq[TITLE_QS];
static uint8_t s_tq_next;

static mp_obj_t apps_title(mp_obj_t self, mp_obj_t h) {
    const moy_app_t *app = app_row(self, h);
    if (app->title_len > 64u) {
        return mp_obj_new_str_copy(&mp_type_str, (const byte *)app->title, app->title_len);
    }
    const qstr_pool_t *pool = MP_STATE_VM(last_pool);
    size_t total = pool->total_prev_len + pool->len;
    for (int i = 0; i < TITLE_QS; i++) {
        if (s_tq[i] != MP_QSTRnull && s_tq[i] < total) {
            size_t n;
            const byte *d = qstr_data(s_tq[i], &n);
            if (n == app->title_len && memcmp(d, app->title, n) == 0) {
                return MP_OBJ_NEW_QSTR(s_tq[i]);
            }
        }
    }
    qstr q = qstr_from_strn(app->title, app->title_len);
    s_tq[s_tq_next++ % TITLE_QS] = q;
    return MP_OBJ_NEW_QSTR(q);
}
static MP_DEFINE_CONST_FUN_OBJ_2(apps_title_obj, apps_title);

static mp_obj_t apps_min_size(mp_obj_t self, mp_obj_t h) {
    const moy_app_t *app = app_row(self, h);
    if (!app->has_min) {
        return mp_const_none;
    }
    mp_obj_t pair[2] = { mp_obj_new_int(app->min_w), mp_obj_new_int(app->min_h) };
    return mp_obj_new_tuple(2, pair);
}
static MP_DEFINE_CONST_FUN_OBJ_2(apps_min_size_obj, apps_min_size);

static mp_obj_t apps_valid(mp_obj_t self, mp_obj_t h) {
    uint32_t v;
    return bool_obj(handle_of(h, &v) && moy_apps_valid(apps_of(self), v));
}
static MP_DEFINE_CONST_FUN_OBJ_2(apps_valid_obj, apps_valid);

static mp_obj_t apps_handles(mp_obj_t self) {
    moy_apps_t *a = apps_of(self);
    mp_obj_list_t *out = MP_OBJ_TO_PTR(mp_obj_new_list(moy_apps_count(a), NULL));
    size_t k = 0;
    for (uint32_t s = 0, n = moy_apps_slots(a); s < n && k < out->len; s++) {
        uint32_t h = moy_apps_at(a, s);
        if (h) {
            out->items[k++] = MP_OBJ_NEW_SMALL_INT(h);
        }
    }
    return MP_OBJ_FROM_PTR(out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(apps_handles_obj, apps_handles);

static mp_obj_t apps_count(mp_obj_t self) {
    return MP_OBJ_NEW_SMALL_INT(moy_apps_count(apps_of(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(apps_count_obj, apps_count);

static mp_obj_t apps_del(mp_obj_t self_in) {
    apps_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->own) {
        moy_apps_free(self->a);
    }
    self->a = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(apps_del_obj, apps_del);

static const mp_rom_map_elem_t apps_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_SLOTS), MP_ROM_INT(MOY_APP_SLOTS) },
    { MP_ROM_QSTR(MP_QSTR_register), MP_ROM_PTR(&apps_register_obj) },
    { MP_ROM_QSTR(MP_QSTR_find), MP_ROM_PTR(&apps_find_obj) },
    { MP_ROM_QSTR(MP_QSTR_app_id), MP_ROM_PTR(&apps_app_id_obj) },
    { MP_ROM_QSTR(MP_QSTR_title), MP_ROM_PTR(&apps_title_obj) },
    { MP_ROM_QSTR(MP_QSTR_min_size), MP_ROM_PTR(&apps_min_size_obj) },
    { MP_ROM_QSTR(MP_QSTR_valid), MP_ROM_PTR(&apps_valid_obj) },
    { MP_ROM_QSTR(MP_QSTR_handles), MP_ROM_PTR(&apps_handles_obj) },
    { MP_ROM_QSTR(MP_QSTR_count), MP_ROM_PTR(&apps_count_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&apps_del_obj) },
};
static MP_DEFINE_CONST_DICT(apps_locals, apps_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    apps_type, MP_QSTR_AppRegistry, MP_TYPE_FLAG_NONE,
    make_new, apps_make_new,
    locals_dict, &apps_locals
    );

// -- BackStack ---------------------------------------------------------------------

// `top_q` is the top's kind as a qstr, interned when the top last changed
// (`top_kind`): the console asks `top()` several times a frame, and interning
// searches the qstr pools, a few tens of us a call on cold caches.
typedef struct {
    mp_obj_base_t base;
    moy_back_t *b;
    bool own;
    qstr top_q;
    moy_kind_t top_kind;
} back_obj_t;

static moy_back_t *back_of(mp_obj_t self) {
    return ((back_obj_t *)MP_OBJ_TO_PTR(self))->b;
}

static mp_obj_t back_make_new(const mp_obj_type_t *type, size_t n_args,
                              size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 0, false);
    back_obj_t *o = mp_obj_malloc_with_finaliser(back_obj_t, type);
    o->b = moy_back_new(&spine_mem);
    if (o->b == NULL) {
        no_memory();
    }
    o->own = true;
    o->top_q = MP_QSTRnull;
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t back_goto(mp_obj_t self, mp_obj_t kind) {
    size_t n;
    const char *s = kind_arg(kind, &n);
    int answer = 0;
    int rc = moy_back_goto(back_of(self), s, n, &answer);
    if (rc != MOY_ROUTE_OK) {
        raise_alloc(rc);
    }
    return MP_OBJ_NEW_SMALL_INT(answer);
}
static MP_DEFINE_CONST_FUN_OBJ_2(back_goto_obj, back_goto);

static mp_obj_t back_remove(mp_obj_t self, mp_obj_t kind) {
    size_t n;
    const char *s = kind_arg(kind, &n);
    int removed = 0;
    moy_back_remove(back_of(self), s, n, &removed);
    return bool_obj(removed);
}
static MP_DEFINE_CONST_FUN_OBJ_2(back_remove_obj, back_remove);

// The root and then the kinds of the sequence `kinds`, bottom to top.
static mp_obj_t back_restore(mp_obj_t self, mp_obj_t kinds) {
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(kinds, &n, &items);
    moy_kind_t ks[MOY_BACK_DEPTH];
    for (size_t i = 0; i < n; i++) {
        size_t len;
        const char *s = kind_arg(items[i], &len);
        if (i < MOY_BACK_DEPTH) {
            ks[i].len = (uint8_t)len;
            memcpy(ks[i].s, s, len);
        }
    }
    if (n >= MOY_BACK_DEPTH) {
        no_space();
    }
    int rc = moy_back_restore(back_of(self), ks, (uint32_t)n);
    if (rc == MOY_ROUTE_BAD) {
        mp_raise_ValueError(MP_ERROR_TEXT("the root, or a kind twice"));
    }
    if (rc != MOY_ROUTE_OK) {
        raise_alloc(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(back_restore_obj, back_restore);

static mp_obj_t back_top(mp_obj_t self) {
    back_obj_t *o = MP_OBJ_TO_PTR(self);
    const moy_kind_t *k = moy_back_top(o->b);
    if (o->top_q == MP_QSTRnull || !moy_kind_is(&o->top_kind, k->s, k->len)) {
        o->top_q = qstr_from_strn(k->s, k->len);
        o->top_kind = *k;
    }
    return MP_OBJ_NEW_QSTR(o->top_q);
}
static MP_DEFINE_CONST_FUN_OBJ_1(back_top_obj, back_top);

// The depth of `kind` from the root, or -1 for an object that is no kind on it.
static int back_find(mp_obj_t self, mp_obj_t kind) {
    if (!mp_obj_is_str(kind)) {
        return -1;
    }
    size_t n;
    const char *s = mp_obj_str_get_data(kind, &n);
    return moy_back_index(back_of(self), s, n);
}

static mp_obj_t back_has(mp_obj_t self, mp_obj_t kind) {
    return bool_obj(back_find(self, kind) >= 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(back_has_obj, back_has);

static mp_obj_t back_index(mp_obj_t self, mp_obj_t kind) {
    return MP_OBJ_NEW_SMALL_INT(back_find(self, kind));
}
static MP_DEFINE_CONST_FUN_OBJ_2(back_index_obj, back_index);

static mp_obj_t back_depth(mp_obj_t self) {
    return MP_OBJ_NEW_SMALL_INT(moy_back_depth(back_of(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(back_depth_obj, back_depth);

static mp_obj_t back_kinds(mp_obj_t self) {
    moy_back_t *b = back_of(self);
    uint32_t n = moy_back_depth(b);
    mp_obj_list_t *out = MP_OBJ_TO_PTR(mp_obj_new_list(n, NULL));
    for (uint32_t i = 0; i < n && i < out->len; i++) {
        out->items[i] = kind_obj(moy_back_at(b, i));
    }
    return MP_OBJ_FROM_PTR(out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(back_kinds_obj, back_kinds);

static mp_obj_t back_del(mp_obj_t self_in) {
    back_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->own) {
        moy_back_free(self->b);
    }
    self->b = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(back_del_obj, back_del);

static const mp_rom_map_elem_t back_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_DEPTH), MP_ROM_INT(MOY_BACK_DEPTH) },
    { MP_ROM_QSTR(MP_QSTR_goto), MP_ROM_PTR(&back_goto_obj) },
    { MP_ROM_QSTR(MP_QSTR_remove), MP_ROM_PTR(&back_remove_obj) },
    { MP_ROM_QSTR(MP_QSTR_restore), MP_ROM_PTR(&back_restore_obj) },
    { MP_ROM_QSTR(MP_QSTR_top), MP_ROM_PTR(&back_top_obj) },
    { MP_ROM_QSTR(MP_QSTR_has), MP_ROM_PTR(&back_has_obj) },
    { MP_ROM_QSTR(MP_QSTR_index), MP_ROM_PTR(&back_index_obj) },
    { MP_ROM_QSTR(MP_QSTR_depth), MP_ROM_PTR(&back_depth_obj) },
    { MP_ROM_QSTR(MP_QSTR_kinds), MP_ROM_PTR(&back_kinds_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&back_del_obj) },
};
static MP_DEFINE_CONST_DICT(back_locals, back_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    back_type, MP_QSTR_BackStack, MP_TYPE_FLAG_NONE,
    make_new, back_make_new,
    locals_dict, &back_locals
    );

// -- Returns -----------------------------------------------------------------------

typedef struct {
    mp_obj_base_t base;
    moy_returns_t *r;
    mp_obj_t apps;          // the registry it reads, kept alive with it
    bool own;
} returns_obj_t;

static moy_returns_t *returns_of(mp_obj_t self) {
    return ((returns_obj_t *)MP_OBJ_TO_PTR(self))->r;
}

static mp_obj_t returns_make_new(const mp_obj_type_t *type, size_t n_args,
                                 size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 1, 1, false);
    if (!mp_obj_is_type(args[0], &apps_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("Returns takes an AppRegistry"));
    }
    returns_obj_t *o = mp_obj_malloc_with_finaliser(returns_obj_t, type);
    o->apps = args[0];
    o->r = moy_returns_new(&spine_mem, apps_of(args[0]));
    if (o->r == NULL) {
        no_memory();
    }
    o->own = true;
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t returns_run(mp_obj_t self, mp_obj_t caller) {
    if (caller == mp_const_none) {
        moy_returns_run(returns_of(self), NULL, 0);
        return mp_const_none;
    }
    size_t n;
    const char *s = kind_arg(caller, &n);
    moy_returns_run(returns_of(self), s, n);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(returns_run_obj, returns_run);

static mp_obj_t returns_caller(mp_obj_t self) {
    return kind_or_none(moy_returns_caller(returns_of(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(returns_caller_obj, returns_caller);

static mp_obj_t returns_spend(mp_obj_t self) {
    moy_kind_t k;
    return moy_returns_spend(returns_of(self), &k) ? kind_obj(&k) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(returns_spend_obj, returns_spend);

static mp_obj_t returns_route(mp_obj_t self, mp_obj_t windowed) {
    return MP_OBJ_NEW_SMALL_INT(
        moy_returns_route(returns_of(self), mp_obj_is_true(windowed)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(returns_route_obj, returns_route);

static mp_obj_t returns_note(mp_obj_t self, mp_obj_t kind) {
    size_t n;
    const char *s = kind_arg(kind, &n);
    int set = 0;
    moy_returns_note(returns_of(self), s, n, &set);
    return bool_obj(set);
}
static MP_DEFINE_CONST_FUN_OBJ_2(returns_note_obj, returns_note);

static mp_obj_t returns_back(mp_obj_t self) {
    return kind_or_none(moy_returns_back(returns_of(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(returns_back_obj, returns_back);

static mp_obj_t returns_take_back(mp_obj_t self) {
    moy_kind_t k;
    return moy_returns_take_back(returns_of(self), &k) ? kind_obj(&k)
                                                       : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(returns_take_back_obj, returns_take_back);

static mp_obj_t returns_del(mp_obj_t self_in) {
    returns_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->own) {
        moy_returns_free(self->r);
    }
    self->r = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(returns_del_obj, returns_del);

static const mp_rom_map_elem_t returns_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&returns_run_obj) },
    { MP_ROM_QSTR(MP_QSTR_caller), MP_ROM_PTR(&returns_caller_obj) },
    { MP_ROM_QSTR(MP_QSTR_spend), MP_ROM_PTR(&returns_spend_obj) },
    { MP_ROM_QSTR(MP_QSTR_route), MP_ROM_PTR(&returns_route_obj) },
    { MP_ROM_QSTR(MP_QSTR_note), MP_ROM_PTR(&returns_note_obj) },
    { MP_ROM_QSTR(MP_QSTR_back), MP_ROM_PTR(&returns_back_obj) },
    { MP_ROM_QSTR(MP_QSTR_take_back), MP_ROM_PTR(&returns_take_back_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&returns_del_obj) },
};
static MP_DEFINE_CONST_DICT(returns_locals, returns_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    returns_type, MP_QSTR_Returns, MP_TYPE_FLAG_NONE,
    make_new, returns_make_new,
    locals_dict, &returns_locals
    );
#endif

// -- Settings ----------------------------------------------------------------------

static const mp_obj_type_t settings_type;

typedef struct {
    mp_obj_base_t base;
    moy_settings_t *s;
    mp_obj_t save;          // the hook that writes the file, or None
    bool own;               // false: a view of the kernel's rows
    bool keeps;             // the console's rows: their text's block is theirs for the boot (file_room)
    char *file;             // file_view()'s text until file_end(), or NULL; the block kept, with `keeps`
    size_t file_cap;        // its bytes, with `keeps`
    mp_obj_t file_view;     // the view over it, emptied when it is replaced
} settings_obj_t;

static moy_settings_t *settings_of(mp_obj_t self) {
    return ((settings_obj_t *)MP_OBJ_TO_PTR(self))->s;
}

// A read-only memoryview over `n` bytes of C memory, and its end: an emptied
// view reads as b"", so one kept past the memory it named reads nothing.
static mp_obj_t c_view(const char *p, size_t n) {
    return mp_obj_new_memoryview(BYTEARRAY_TYPECODE, n, (void *)p);
}

static void c_view_end(mp_obj_t view) {
    if (view != MP_OBJ_NULL) {
        ((mp_obj_array_t *)MP_OBJ_TO_PTR(view))->len = 0;
    }
}

// A block of `n` bytes for file_view()'s text; false with no memory for it.
// The console's settings keep theirs from their load on, with a KiB to grow
// in, so a person's change is saved with PSRAM and the region both full. Any
// other rows' lives until file_end(), in the region's room where PSRAM has none.
static bool file_room(settings_obj_t *o, size_t n) {
    if (!o->keeps) {
        o->file = moy_kalloc(n, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE);
        return o->file != NULL || (o->file = spine_alloc(n)) != NULL;
    }
    if (n <= o->file_cap) {
        return true;
    }
    size_t cap = (n + 2047u) & ~(size_t)1023u;
    char *p = spine_alloc(cap);
    if (p == NULL) {
        return false;
    }
    moy_kfree(o->file);
    o->file = p;
    o->file_cap = cap;
    return true;
}

// file_view()'s view emptied, its text let go where the rows keep no block.
static void file_end(settings_obj_t *o) {
    c_view_end(o->file_view);
    if (!o->keeps) {
        moy_kfree(o->file);
        o->file = NULL;
    }
}

// The rows' saver (moy_settings_saver): the object's hook, called with
// nothing: it writes file_view(), whose text goes when the hook ends. What
// the hook raises is held and raised by settings_raise() once the C flush has
// returned and let its lock go.
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_spine_save_exc);

static int settings_saver(void *ctx) {
    settings_obj_t *o = ctx;
    if (o->save == mp_const_none) {
        return 0;
    }
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t r = mp_call_function_0(o->save);
        nlr_pop();
        file_end(o);
        return r != mp_const_false;
    }
    file_end(o);
    MP_STATE_VM(moy_spine_save_exc) = MP_OBJ_FROM_PTR(nlr.ret_val);
    return 0;
}

// Raise what the last saver call raised, if it raised.
void moy_spine_settings_raise(void) {
    mp_obj_t exc = MP_STATE_VM(moy_spine_save_exc);
    if (exc != MP_OBJ_NULL) {
        MP_STATE_VM(moy_spine_save_exc) = MP_OBJ_NULL;
        nlr_raise(exc);
    }
}

// The C rows a Settings object holds, or NULL for any other object: what
// native/moy_app's binding writes prefs into.
moy_settings_t *moy_spine_settings_of(mp_obj_t o) {
    return mp_obj_is_type(o, &settings_type) ? settings_of(o) : NULL;
}

static mp_obj_t settings_make_new(const mp_obj_type_t *type, size_t n_args,
                                  size_t n_kw, const mp_obj_t *all_args) {
    enum { ARG_save };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_save, MP_ARG_OBJ, { .u_obj = mp_const_none } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed),
                              allowed, args);
    settings_obj_t *o = mp_obj_malloc_with_finaliser(settings_obj_t, type);
    o->save = args[ARG_save].u_obj;
    o->own = true;
    o->keeps = false;
    o->file = NULL;
    o->file_view = MP_OBJ_NULL;
    o->s = moy_settings_new(&spine_mem);
    if (o->s == NULL) {
        no_memory();
    }
    moy_settings_saver(o->s, settings_saver, o);
    return MP_OBJ_FROM_PTR(o);
}

static MP_NORETURN void raise_settings(int rc) {
    if (rc == MOY_SETTINGS_NOMEM) {
        no_memory();
    }
    if (rc == MOY_SETTINGS_BADKEY) {
        mp_raise_ValueError(MP_ERROR_TEXT("an empty settings key"));
    }
    mp_raise_ValueError(MP_ERROR_TEXT("not JSON the settings store holds"));
}

static const char *settings_key(mp_obj_t key, size_t *len) {
    const char *s = str_arg(key, len, MP_ERROR_TEXT("a settings key is a str"));
    if (*len == 0u) {
        mp_raise_ValueError(MP_ERROR_TEXT("an empty settings key"));
    }
    return s;
}

// The builtin json, straight from the module table: an import of an
// extensible built-in searches every sys.path entry first, a filesystem
// stat each (15 ms on a T-Deck, 32 ms on a card-booted Guition S3).
static mp_obj_t json_call(qstr name, mp_obj_t arg) {
    mp_obj_t json = mp_module_get_builtin(MP_QSTR_json, true);
    return mp_call_function_1(mp_load_attr(json, name), arg);
}

static int is_digit_run(const char *p, size_t n) {
    for (size_t i = 0; i < n; i++) {
        if (p[i] < '0' || p[i] > '9') {
            return 0;
        }
    }
    return n > 0;
}

// A row's JSON text as the value json.loads makes of it. null, the booleans,
// small integers and strings with no escapes are made here, so a read on the
// frame path does not go through the json module; anything else does.
static mp_obj_t settings_decode(const char *j, size_t n) {
    if (n == 4 && memcmp(j, "null", 4) == 0) {
        return mp_const_none;
    }
    if (n == 4 && memcmp(j, "true", 4) == 0) {
        return mp_const_true;
    }
    if (n == 5 && memcmp(j, "false", 5) == 0) {
        return mp_const_false;
    }
    size_t sign = n > 0 && j[0] == '-';
    if (n - sign >= 1 && n - sign <= 9 && is_digit_run(j + sign, n - sign)
        && (j[sign] != '0' || n - sign == 1)) {
        mp_int_t v = 0;
        for (size_t i = sign; i < n; i++) {
            v = v * 10 + (j[i] - '0');
        }
        return mp_obj_new_int(sign ? -v : v);
    }
    if (n >= 2 && j[0] == '"' && j[n - 1] == '"') {
        size_t k = 1;
        while (k < n - 1 && j[k] != '\\' && (unsigned char)j[k] >= 0x20) {
            k++;
        }
        if (k == n - 1) {
            return mp_obj_new_str_copy(&mp_type_str, (const byte *)j + 1, n - 2);
        }
    }
    return json_call(MP_QSTR_loads, mp_obj_new_str_copy(&mp_type_str, (const byte *)j, n));
}

// fn(ctx) under the settings lock (moy_settings.h, THE SETTINGS LOCK), let go
// on a raise too: the kernel's rows are a program's task's as well.
static mp_obj_t settings_locked(mp_obj_t (*fn)(void *), void *ctx) {
    moy_settings_lock();
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t r = fn(ctx);
        nlr_pop();
        moy_settings_unlock();
        return r;
    }
    moy_settings_unlock();
    nlr_jump(nlr.ret_val);
}

// The kept text's block made for the rows as they are; refused, the next save
// asks again.
static mp_obj_t file_keep_locked(void *ctx) {
    settings_obj_t *o = ctx;
    file_end(o);
    file_room(o, moy_settings_file(o->s, NULL, 0) + 1u);
    return mp_const_none;
}

static mp_obj_t settings_load(mp_obj_t self, mp_obj_t text) {
    size_t n;
    const char *s = str_arg(text, &n, MP_ERROR_TEXT("the settings text is a str"));
    uint32_t rows;
    int rc = moy_settings_load(settings_of(self), s, n, &rows);
    if (rc != MOY_SETTINGS_OK) {
        raise_settings(rc);
    }
    settings_obj_t *o = MP_OBJ_TO_PTR(self);
    if (o->keeps) {
        settings_locked(file_keep_locked, o);
    }
    return MP_OBJ_NEW_SMALL_INT(rows);
}
static MP_DEFINE_CONST_FUN_OBJ_2(settings_load_obj, settings_load);

// Replace every row with `d`'s items, each value encoded by json.dumps: the
// object's text is what load reads, so a value that cannot be encoded raises
// before any row changes.
static mp_obj_t settings_adopt(mp_obj_t self, mp_obj_t d) {
    if (!mp_obj_is_dict_or_ordereddict(d)) {
        mp_raise_TypeError(MP_ERROR_TEXT("adopt takes a dict"));
    }
    mp_obj_t it = mp_getiter(d, NULL), k;
    while ((k = mp_iternext(it)) != MP_OBJ_STOP_ITERATION) {
        size_t n;
        settings_key(k, &n);
    }
    return settings_load(self, json_call(MP_QSTR_dumps, d));
}
static MP_DEFINE_CONST_FUN_OBJ_2(settings_adopt_obj, settings_adopt);

typedef struct {
    moy_settings_t *s;
    const char *k;
    size_t kn;
} row_arg_t;

// The row's text as a str, or MP_OBJ_NULL: copied while the lock holds it.
static mp_obj_t row_text(void *ctx) {
    row_arg_t *a = ctx;
    const char *j;
    size_t jn;
    if (!moy_settings_get(a->s, a->k, a->kn, &j, &jn)) {
        return MP_OBJ_NULL;
    }
    return mp_obj_new_str_copy(&mp_type_str, (const byte *)j, jn);
}

static mp_obj_t settings_get(size_t n_args, const mp_obj_t *args) {
    row_arg_t a = { settings_of(args[0]), NULL, 0 };
    a.k = settings_key(args[1], &a.kn);
    mp_obj_t t = settings_locked(row_text, &a);
    if (t == MP_OBJ_NULL) {
        return n_args > 2 ? args[2] : mp_const_none;
    }
    size_t jn;
    const char *j = mp_obj_str_get_data(t, &jn);
    return settings_decode(j, jn);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(settings_get_obj, 2, 3, settings_get);

static mp_obj_t settings_text(mp_obj_t self, mp_obj_t key) {
    row_arg_t a = { settings_of(self), NULL, 0 };
    a.k = settings_key(key, &a.kn);
    mp_obj_t t = settings_locked(row_text, &a);
    return t == MP_OBJ_NULL ? mp_const_none : t;
}
static MP_DEFINE_CONST_FUN_OBJ_2(settings_text_obj, settings_text);

static mp_obj_t dump_locked(void *ctx) {
    moy_settings_t *s = ctx;
    vstr_t vstr;
    vstr_init_len(&vstr, moy_settings_dump(s, NULL, 0));
    moy_settings_dump(s, vstr.buf, vstr.len);
    return mp_obj_new_str_from_vstr(&vstr);
}

static mp_obj_t settings_dump(mp_obj_t self) {
    return settings_locked(dump_locked, settings_of(self));
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_dump_obj, settings_dump);

// load_file(text) -> the lines passed over: the rows are the settings file's
// (moy_settings_load_file, the file's one reader).
static mp_obj_t settings_load_file(mp_obj_t self, mp_obj_t text) {
    size_t n;
    const char *s = str_arg(text, &n, MP_ERROR_TEXT("the settings text is a str"));
    uint32_t rows, passed;
    int rc = moy_settings_load_file(settings_of(self), s, n, &rows, &passed);
    if (rc != MOY_SETTINGS_OK) {
        raise_settings(rc);
    }
    return MP_OBJ_NEW_SMALL_INT(passed);
}
static MP_DEFINE_CONST_FUN_OBJ_2(settings_load_file_obj, settings_load_file);

// file() -> the settings file's text for the rows (moy_settings_file, its one
// writer).
static mp_obj_t file_locked(void *ctx) {
    moy_settings_t *s = ctx;
    vstr_t vstr;
    vstr_init_len(&vstr, moy_settings_file(s, NULL, 0));
    moy_settings_file(s, vstr.buf, vstr.len);
    return mp_obj_new_str_from_vstr(&vstr);
}

static mp_obj_t settings_file(mp_obj_t self) {
    return settings_locked(file_locked, settings_of(self));
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_file_obj, settings_file);

// file_view() -> file()'s text as a read-only memoryview over this object's
// own C buffer (spine_alloc's: PSRAM on a board), never the Python heap: what
// a save hook writes, so a write needs no free run of the file's length in a
// heap that may have none. The text is the console's until file_end(), which
// the save hook's end calls and anything else that reads a view calls itself
// (file_room says whose block it is in). It is the rows' one view, made at the
// first call and pointed at the text again at each one after, so a save late in
// a boot makes no block that lasts (#456's gc walk found the one each save left).
static mp_obj_t file_view_locked(void *ctx) {
    settings_obj_t *o = ctx;
    size_t n = moy_settings_file(o->s, NULL, 0);
    file_end(o);
    if (!file_room(o, n + 1u)) {
        no_memory();
    }
    moy_settings_file(o->s, o->file, n);
    return mp_obj_new_int_from_uint(n);
}

static mp_obj_t settings_file_view(mp_obj_t self_in) {
    settings_obj_t *o = MP_OBJ_TO_PTR(self_in);
    c_view_end(o->file_view);
    size_t n = mp_obj_get_int(settings_locked(file_view_locked, o));
    if (o->file_view == MP_OBJ_NULL) {
        o->file_view = c_view(o->file, n);
    } else {
        mp_obj_array_t *v = MP_OBJ_TO_PTR(o->file_view);
        v->items = o->file;
        v->len = n;
    }
    return o->file_view;
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_file_view_obj, settings_file_view);

static mp_obj_t settings_file_end(mp_obj_t self_in) {
    file_end(MP_OBJ_TO_PTR(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_file_end_obj, settings_file_end);

// The write hook, when the store is dirty: True when it is clean afterwards.
static mp_obj_t settings_flush(mp_obj_t self_in) {
    int clean = moy_settings_flush(settings_of(self_in));
    moy_spine_settings_raise();
    return bool_obj(clean);
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_flush_obj, settings_flush);

static mp_obj_t settings_dirty(mp_obj_t self) {
    return bool_obj(moy_settings_dirty(settings_of(self)) != 0u);
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_dirty_obj, settings_dirty);

// The saver's write did not land (moy_settings_unlanded). It makes no object:
// the write most likely fails with the memory full.
static mp_obj_t settings_unlanded(mp_obj_t self) {
    moy_settings_unlanded(settings_of(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_unlanded_obj, settings_unlanded);

// The changes since the rows were made (moy_settings_gen), a small int.
static mp_obj_t settings_gen(mp_obj_t self) {
    return MP_OBJ_NEW_SMALL_INT((mp_int_t)(moy_settings_gen(settings_of(self)) & 0x3fffffffu));
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_gen_obj, settings_gen);

// The gen `key`'s row was last written at (moy_settings_stamp), 0 for none, a small int.
static mp_obj_t settings_stamp(mp_obj_t self, mp_obj_t key) {
    size_t kn;
    const char *k = settings_key(key, &kn);
    return MP_OBJ_NEW_SMALL_INT((mp_int_t)(moy_settings_stamp(settings_of(self), k, kn) & 0x3fffffffu));
}
static MP_DEFINE_CONST_FUN_OBJ_2(settings_stamp_obj, settings_stamp);

// `text` as `key`'s row, kept as written: the text is checked before the key,
// as the Python twin does.
static void settings_store(mp_obj_t self, mp_obj_t key, mp_obj_t text,
                           mp_obj_t persist) {
    size_t jn, kn;
    const char *j;
    mp_buffer_info_t bi;
    if (mp_obj_is_str(text)) {
        j = mp_obj_str_get_data(text, &jn);
    } else if (mp_get_buffer(text, &bi, MP_BUFFER_READ)) {
        j = bi.buf;             // its UTF-8 bytes (a bytearray a caller edits in place)
        jn = bi.len;
    } else {
        mp_raise_TypeError(MP_ERROR_TEXT("a settings value is JSON text"));
    }
    if (moy_settings_validate(j, jn) != MOY_SETTINGS_OK) {
        raise_settings(MOY_SETTINGS_BADJSON);
    }
    const char *k = settings_key(key, &kn);
    int rc = moy_settings_set(settings_of(self), k, kn, j, jn);
    if (rc != MOY_SETTINGS_OK) {
        raise_settings(rc);
    }
    if (mp_obj_is_true(persist)) {
        settings_flush(self);
    }
}

static mp_obj_t settings_set_kw(size_t n_args, const mp_obj_t *pos_args,
                                mp_map_t *kw_args, bool as_text) {
    enum { ARG_key, ARG_value, ARG_persist };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_key, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_value, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_persist, MP_ARG_OBJ, { .u_obj = mp_const_true } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args - 1, pos_args + 1, kw_args, MP_ARRAY_SIZE(allowed),
                     allowed, args);
    mp_obj_t text = args[ARG_value].u_obj;
    if (!as_text) {
        text = json_call(MP_QSTR_dumps, text);
    }
    settings_store(pos_args[0], args[ARG_key].u_obj, text, args[ARG_persist].u_obj);
    return mp_const_none;
}

// set(key, value, persist=True): the value as json.dumps writes it.
static mp_obj_t settings_set(size_t n_args, const mp_obj_t *pos_args,
                             mp_map_t *kw_args) {
    return settings_set_kw(n_args, pos_args, kw_args, false);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(settings_set_obj, 3, settings_set);

static mp_obj_t settings_set_text(size_t n_args, const mp_obj_t *pos_args,
                                  mp_map_t *kw_args) {
    return settings_set_kw(n_args, pos_args, kw_args, true);
}
static MP_DEFINE_CONST_FUN_OBJ_KW(settings_set_text_obj, 3, settings_set_text);

static mp_obj_t settings_delete(size_t n_args, const mp_obj_t *pos_args,
                                mp_map_t *kw_args) {
    enum { ARG_key, ARG_persist };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_key, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_persist, MP_ARG_OBJ, { .u_obj = mp_const_true } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args - 1, pos_args + 1, kw_args, MP_ARRAY_SIZE(allowed),
                     allowed, args);
    size_t kn;
    const char *k = settings_key(args[ARG_key].u_obj, &kn);
    if (!moy_settings_delete(settings_of(pos_args[0]), k, kn)) {
        return mp_const_false;
    }
    if (mp_obj_is_true(args[ARG_persist].u_obj)) {
        settings_flush(pos_args[0]);
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(settings_delete_obj, 2, settings_delete);

// forget_service(name, consent=False) -> whether a row changed
// (moy_settings.h, AN APP'S SERVICE), written then.
static mp_obj_t settings_forget_service(size_t n_args, const mp_obj_t *a) {
    mp_obj_t self = a[0];
    int rc = moy_settings_forget_service(settings_of(self), mp_obj_str_get_str(a[1]),
                                         n_args > 2 && mp_obj_is_true(a[2]));
    if (rc < 0) {
        raise_settings(MOY_SETTINGS_NOMEM);
    }
    if (rc) {
        settings_flush(self);
    }
    return mp_obj_new_bool(rc);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(settings_forget_service_obj, 2, 3, settings_forget_service);

static mp_obj_t keys_locked(void *ctx) {
    moy_settings_t *s = ctx;
    uint32_t n = moy_settings_count(s);
    mp_obj_list_t *out = MP_OBJ_TO_PTR(mp_obj_new_list(n, NULL));
    for (uint32_t i = 0; i < n && i < out->len; i++) {
        const char *k, *j;
        size_t kn, jn;
        moy_settings_at(s, i, &k, &kn, &j, &jn);
        out->items[i] = mp_obj_new_str_copy(&mp_type_str, (const byte *)k, kn);
    }
    return MP_OBJ_FROM_PTR(out);
}

static mp_obj_t settings_keys(mp_obj_t self) {
    return settings_locked(keys_locked, settings_of(self));
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_keys_obj, settings_keys);

static mp_obj_t settings_del(mp_obj_t self_in) {
    settings_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->s == NULL) {
        return mp_const_none;
    }
    if (self->own) {
        moy_settings_free(self->s);
    } else if (moy_settings_saver_ctx(self->s) == self) {
        // The kernel's rows outlive this VM: their saver goes with the view.
        moy_settings_saver(self->s, NULL, NULL);
    }
    self->s = NULL;
    self->keeps = false;
    file_end(self);
    self->file_view = MP_OBJ_NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(settings_del_obj, settings_del);

static const mp_rom_map_elem_t settings_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_load), MP_ROM_PTR(&settings_load_obj) },
    { MP_ROM_QSTR(MP_QSTR_adopt), MP_ROM_PTR(&settings_adopt_obj) },
    { MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&settings_get_obj) },
    { MP_ROM_QSTR(MP_QSTR_text), MP_ROM_PTR(&settings_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_set), MP_ROM_PTR(&settings_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_text), MP_ROM_PTR(&settings_set_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_delete), MP_ROM_PTR(&settings_delete_obj) },
    { MP_ROM_QSTR(MP_QSTR_forget_service), MP_ROM_PTR(&settings_forget_service_obj) },
    { MP_ROM_QSTR(MP_QSTR_dirty), MP_ROM_PTR(&settings_dirty_obj) },
    { MP_ROM_QSTR(MP_QSTR_unlanded), MP_ROM_PTR(&settings_unlanded_obj) },
    { MP_ROM_QSTR(MP_QSTR_gen), MP_ROM_PTR(&settings_gen_obj) },
    { MP_ROM_QSTR(MP_QSTR_stamp), MP_ROM_PTR(&settings_stamp_obj) },
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&settings_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_keys), MP_ROM_PTR(&settings_keys_obj) },
    { MP_ROM_QSTR(MP_QSTR_dump), MP_ROM_PTR(&settings_dump_obj) },
    { MP_ROM_QSTR(MP_QSTR_load_file), MP_ROM_PTR(&settings_load_file_obj) },
    { MP_ROM_QSTR(MP_QSTR_file), MP_ROM_PTR(&settings_file_obj) },
    { MP_ROM_QSTR(MP_QSTR_file_view), MP_ROM_PTR(&settings_file_view_obj) },
    { MP_ROM_QSTR(MP_QSTR_file_end), MP_ROM_PTR(&settings_file_end_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&settings_del_obj) },
};
static MP_DEFINE_CONST_DICT(settings_locals, settings_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    settings_type, MP_QSTR_Settings, MP_TYPE_FLAG_NONE,
    make_new, settings_make_new,
    locals_dict, &settings_locals
    );

// -- Prefs: the apps' prefs, one Settings a namespace ---------------------------------

// The table of every app's prefs stores (moy_settings.h, THE APPS' PREFS):
// rows(ns) is namespace `ns`'s store as a Settings that shares it (made where
// none is held; None for a namespace no store holds when `make` is False),
// names() the namespaces held, flush() every dirty store written, gen() the
// changes to any store. Each store's write lands through `save(ns)`, which
// writes the namespace's file from rows(ns).file_view() and answers False
// where it failed (the store stays dirty and the next write carries it).
typedef struct {
    mp_obj_base_t base;
    moy_prefs_t *p;
    mp_obj_t save;          // save(ns), or None
    bool own;               // false: a view of the kernel's table
} prefs_obj_t;

static const mp_obj_type_t prefs_type;

static int prefs_saver(void *ctx, const char *ns, size_t n, moy_settings_t *rows) {
    (void)rows;
    prefs_obj_t *o = ctx;
    if (o->save == mp_const_none) {
        return 0;
    }
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t r = mp_call_function_1(o->save, mp_obj_new_str(ns, n));
        nlr_pop();
        return r != mp_const_false;
    }
    MP_STATE_VM(moy_spine_save_exc) = MP_OBJ_FROM_PTR(nlr.ret_val);
    return 0;
}

static prefs_obj_t *prefs_view(moy_prefs_t *p, mp_obj_t save, bool own) {
    prefs_obj_t *o = mp_obj_malloc_with_finaliser(prefs_obj_t, &prefs_type);
    o->p = p;
    o->save = save;
    o->own = own;
    moy_prefs_saver(p, prefs_saver, o);
    return o;
}

static mp_obj_t prefs_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw,
                               const mp_obj_t *all_args) {
    (void)type;
    enum { ARG_save };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_save, MP_ARG_OBJ, { .u_obj = mp_const_none } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed),
                              allowed, args);
    moy_prefs_t *p = moy_prefs_new(&spine_mem);
    if (p == NULL) {
        no_memory();
    }
    return MP_OBJ_FROM_PTR(prefs_view(p, args[ARG_save].u_obj, true));
}

static moy_prefs_t *prefs_of(mp_obj_t self) {
    return ((prefs_obj_t *)MP_OBJ_TO_PTR(self))->p;
}

// The C table a Prefs object holds, or NULL for any other object: what
// native/moy_app's and moy_net's bindings reach the apps' prefs through.
moy_prefs_t *moy_spine_prefs_of(mp_obj_t o) {
    return mp_obj_is_type(o, &prefs_type) ? prefs_of(o) : NULL;
}

static mp_obj_t prefs_rows(size_t n_args, const mp_obj_t *args) {
    size_t n;
    const char *ns = mp_obj_str_get_data(args[1], &n);
    bool make = n_args < 3 || mp_obj_is_true(args[2]);
    moy_settings_t *rows = moy_prefs_rows(prefs_of(args[0]), ns, n, make);
    if (rows == NULL) {
        if (!make) {
            return mp_const_none;
        }
        if (n == 0u || n > MOY_PREFS_NS_MAX) {
            mp_raise_ValueError(MP_ERROR_TEXT("a prefs namespace is 1 to 63 bytes"));
        }
        no_memory();
    }
    settings_obj_t *o = mp_obj_malloc_with_finaliser(settings_obj_t, &settings_type);
    o->s = rows;
    o->save = mp_const_none;
    o->own = false;
    o->keeps = false;
    o->file = NULL;
    o->file_view = MP_OBJ_NULL;
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(prefs_rows_obj, 2, 3, prefs_rows);

static mp_obj_t prefs_names(mp_obj_t self) {
    moy_prefs_t *p = prefs_of(self);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    moy_settings_lock();
    const char *ns;
    size_t n;
    moy_settings_t *rows;
    for (uint32_t i = 0; moy_prefs_at(p, i, &ns, &n, &rows); i++) {
        if (moy_settings_count(rows) > 0u) {
            mp_obj_list_append(out, mp_obj_new_str(ns, n));
        }
    }
    moy_settings_unlock();
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(prefs_names_obj, prefs_names);

static mp_obj_t prefs_flush(mp_obj_t self) {
    int clean = moy_prefs_flush(prefs_of(self));
    moy_spine_settings_raise();
    return bool_obj(clean);
}
static MP_DEFINE_CONST_FUN_OBJ_1(prefs_flush_obj, prefs_flush);

static mp_obj_t prefs_gen(mp_obj_t self) {
    return MP_OBJ_NEW_SMALL_INT((mp_int_t)(moy_prefs_gen(prefs_of(self)) & 0x3fffffffu));
}
static MP_DEFINE_CONST_FUN_OBJ_1(prefs_gen_obj, prefs_gen);

static mp_obj_t prefs_clear(mp_obj_t self) {
    moy_prefs_clear(prefs_of(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(prefs_clear_obj, prefs_clear);

// agree(ns, text) / merge(ns, text): moy_settings.h's THE MERGE.
static mp_obj_t prefs_agree(mp_obj_t self, mp_obj_t ns_in, mp_obj_t text_in) {
    size_t n, len;
    const char *ns = mp_obj_str_get_data(ns_in, &n);
    const char *text = mp_obj_str_get_data(text_in, &len);
    return bool_obj(moy_prefs_agree(prefs_of(self), ns, n, text, len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(prefs_agree_obj, prefs_agree);

static mp_obj_t prefs_merge(mp_obj_t self, mp_obj_t ns_in, mp_obj_t text_in) {
    size_t n, len;
    const char *ns = mp_obj_str_get_data(ns_in, &n);
    const char *text = mp_obj_str_get_data(text_in, &len);
    return bool_obj(moy_prefs_merge(prefs_of(self), ns, n, text, len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(prefs_merge_obj, prefs_merge);

static mp_obj_t prefs_del(mp_obj_t self_in) {
    prefs_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->p == NULL) {
        return mp_const_none;
    }
    if (self->own) {
        moy_prefs_free(self->p);
    } else if (moy_prefs_saver_ctx(self->p) == self) {
        // The kernel's stores outlive this VM: their saver goes with the view.
        moy_prefs_saver(self->p, NULL, NULL);
    }
    self->p = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(prefs_del_obj, prefs_del);

static const mp_rom_map_elem_t prefs_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_rows), MP_ROM_PTR(&prefs_rows_obj) },
    { MP_ROM_QSTR(MP_QSTR_names), MP_ROM_PTR(&prefs_names_obj) },
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&prefs_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_gen), MP_ROM_PTR(&prefs_gen_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&prefs_clear_obj) },
    { MP_ROM_QSTR(MP_QSTR_agree), MP_ROM_PTR(&prefs_agree_obj) },
    { MP_ROM_QSTR(MP_QSTR_merge), MP_ROM_PTR(&prefs_merge_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&prefs_del_obj) },
};
static MP_DEFINE_CONST_DICT(prefs_locals, prefs_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    prefs_type, MP_QSTR_Prefs, MP_TYPE_FLAG_NONE,
    make_new, prefs_make_new,
    locals_dict, &prefs_locals
    );

#ifdef MOY_CONSOLE
// -- CrashGuard: the strike ledger over the settings rows ----------------------------

// runtime/shell/crash_guard.py's CrashGuard, call for call: the slot's text is read
// with moy_settings_get, copied under the settings lock, and written with the same persisting write Settings.set
// makes. The OPEN id is mirrored through the hook set_mirror() was given (the
// kernel's moy_crash.arm), called as hook(role, id or None).
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_spine_mirror);

typedef struct {
    mp_obj_base_t base;
    mp_obj_t store;
    mp_obj_t key;
    mp_obj_t armed;
    mp_obj_t proof;
    mp_int_t frames;
    mp_uint_t since;        // mp_hal_ticks_ms of the arming
    mp_int_t role;
} guard_obj_t;

#define GUARD_STRIKES 3
#define GUARD_HEAL_FRAMES 3
#define GUARD_HEAL_MS 2000

static mp_obj_t guard_make_new(const mp_obj_type_t *type, size_t n_args,
                               size_t n_kw, const mp_obj_t *all_args) {
    enum { ARG_store, ARG_key };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_store, MP_ARG_REQUIRED | MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
        { MP_QSTR_key, MP_ARG_OBJ, { .u_obj = MP_OBJ_NULL } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed),
                              allowed, args);
    if (!mp_obj_is_type(args[ARG_store].u_obj, &settings_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("a ledger's store is a Settings"));
    }
    guard_obj_t *o = mp_obj_malloc(guard_obj_t, type);
    o->store = args[ARG_store].u_obj;
    o->key = args[ARG_key].u_obj == MP_OBJ_NULL
        ? MP_OBJ_NEW_QSTR(MP_QSTR_app_guard) : args[ARG_key].u_obj;
    o->armed = mp_const_none;
    o->proof = mp_const_none;
    o->frames = 0;
    o->since = 0;
    size_t kn;
    const char *k = str_arg(o->key, &kn, MP_ERROR_TEXT("a ledger key is a str"));
    o->role = (kn == 15 && memcmp(k, "wallpaper_guard", 15) == 0) ? 2 : 1;
    return MP_OBJ_FROM_PTR(o);
}

static guard_obj_t *guard_of(mp_obj_t self) {
    return MP_OBJ_TO_PTR(self);
}

// The slot's text, or NULL when the store has no row for the key.
static const char *guard_slot(guard_obj_t *g, size_t *n) {
    row_arg_t a = { settings_of(g->store), NULL, 0 };
    a.k = str_arg(g->key, &a.kn, MP_ERROR_TEXT("a ledger key is a str"));
    mp_obj_t t = settings_locked(row_text, &a);
    if (t == MP_OBJ_NULL) {
        return NULL;
    }
    return mp_obj_str_get_data(t, n);
}

static mp_obj_t as_str(mp_obj_t o) {
    return mp_obj_is_str(o) ? o : mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_str), o);
}

// `o` as the JSON text json.dumps writes for it.
static mp_obj_t as_json(mp_obj_t o) {
    return json_call(MP_QSTR_dumps, o);
}

static void guard_mirror(guard_obj_t *g, mp_obj_t cid) {
    mp_obj_t hook = MP_STATE_VM(moy_spine_mirror);
    if (hook != MP_OBJ_NULL && hook != mp_const_none) {
        mp_call_function_2(hook, MP_OBJ_NEW_SMALL_INT(g->role), cid);
    }
}

static mp_int_t guard_strikes(guard_obj_t *g, mp_obj_t cid) {
    size_t n, idn;
    const char *slot = guard_slot(g, &n);
    mp_obj_t id = as_json(as_str(cid));
    const char *i = str_arg(id, &idn, MP_ERROR_TEXT("an id is a str"));
    return moy_ledger_strikes(slot, n, i, idn);
}

// Apply `op` to the slot and write the result: true when something was written.
static bool guard_edit(guard_obj_t *g, int op, mp_obj_t cid, mp_obj_t proof) {
    size_t n, idn, pn = 0;
    const char *slot = guard_slot(g, &n);
    mp_obj_t id = as_json(as_str(cid));
    const char *i = str_arg(id, &idn, MP_ERROR_TEXT("an id is a str"));
    const char *p = NULL;
    mp_obj_t pj = mp_const_none;
    if (proof != mp_const_none) {
        pj = as_json(proof);
        p = str_arg(pj, &pn, MP_ERROR_TEXT("a proof is JSON text"));
    }
    char *out = NULL;
    size_t outn = 0;
    int rc = moy_ledger_edit(&spine_mem, slot, n, op, i, idn, p, pn, &out, &outn);
    if (rc < 0) {
        no_memory();
    }
    if (rc == 0) {
        return false;
    }
    mp_obj_t text = mp_obj_new_str_copy(&mp_type_str, (const byte *)out, outn);
    spine_mem.release(out, outn);
    settings_store(g->store, g->key, text, mp_const_true);
    return true;
}

static mp_obj_t guard_strikes_m(mp_obj_t self, mp_obj_t cid) {
    return MP_OBJ_NEW_SMALL_INT(guard_strikes(guard_of(self), cid));
}
static MP_DEFINE_CONST_FUN_OBJ_2(guard_strikes_obj, guard_strikes_m);

static mp_obj_t guard_disabled(mp_obj_t self, mp_obj_t cid) {
    return bool_obj(guard_strikes(guard_of(self), cid) >= GUARD_STRIKES);
}
static MP_DEFINE_CONST_FUN_OBJ_2(guard_disabled_obj, guard_disabled);

static mp_obj_t guard_last_open(mp_obj_t self) {
    size_t n, vn;
    const char *v;
    const char *slot = guard_slot(guard_of(self), &n);
    if (slot == NULL || !moy_ledger_get(slot, n, "open", &v, &vn)) {
        return mp_const_none;
    }
    return settings_decode(v, vn);
}
static MP_DEFINE_CONST_FUN_OBJ_1(guard_last_open_obj, guard_last_open);

static mp_obj_t guard_release(mp_obj_t self) {
    guard_obj_t *g = guard_of(self);
    if (g->armed != mp_const_none) {
        guard_mirror(g, mp_const_none);
    }
    g->armed = mp_const_none;
    g->proof = mp_const_none;
    g->frames = 0;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(guard_release_obj, guard_release);

static mp_obj_t guard_arm(size_t n_args, const mp_obj_t *args) {
    guard_obj_t *g = guard_of(args[0]);
    mp_obj_t cid = as_str(args[1]);
    mp_obj_t proof = n_args > 2 ? args[2] : mp_const_none;
    if (guard_strikes(g, cid) >= GUARD_STRIKES) {
        guard_release(args[0]);
        return mp_const_false;
    }
    g->since = mp_hal_ticks_ms();
    if (mp_obj_equal(cid, g->armed) && mp_obj_equal(proof, g->proof)) {
        g->frames = 0;
        return mp_const_true;
    }
    if (proof != mp_const_none) {
        size_t n, idn, pn;
        const char *slot = guard_slot(g, &n);
        mp_obj_t id = as_json(cid), pj = as_json(proof);
        const char *i = str_arg(id, &idn, MP_ERROR_TEXT("an id is a str"));
        const char *p = str_arg(pj, &pn, MP_ERROR_TEXT("a proof is JSON text"));
        if (moy_ledger_proven_is(slot, n, i, idn, p, pn)) {
            guard_release(args[0]);
            if (guard_strikes(g, cid) > 0) {   // its heal clears them
                g->armed = cid;
                g->proof = proof;
            }
            return mp_const_true;
        }
    }
    g->armed = cid;
    g->proof = proof;
    g->frames = 0;
    guard_edit(g, MOY_LEDGER_ARM, cid, mp_const_none);
    guard_mirror(g, cid);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(guard_arm_obj, 2, 3, guard_arm);

static mp_obj_t guard_heal(mp_obj_t self) {
    guard_obj_t *g = guard_of(self);
    mp_obj_t cid = g->armed;
    if (cid == mp_const_none) {
        return mp_const_false;
    }
    g->armed = mp_const_none;
    guard_mirror(g, mp_const_none);
    mp_obj_t proof = g->proof;
    guard_edit(g, MOY_LEDGER_HEAL, cid, proof);
    g->proof = mp_const_none;
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_1(guard_heal_obj, guard_heal);

static mp_obj_t guard_frame(mp_obj_t self) {
    guard_obj_t *g = guard_of(self);
    if (g->armed == mp_const_none) {
        return mp_const_false;
    }
    g->frames++;
    if (g->frames < GUARD_HEAL_FRAMES) {
        return mp_const_false;
    }
    return guard_heal(self);
}
static MP_DEFINE_CONST_FUN_OBJ_1(guard_frame_obj, guard_frame);

// Asked at every frame of a guarded run (Player.stood).
static mp_obj_t guard_due(mp_obj_t self, mp_obj_t cid) {
    guard_obj_t *g = guard_of(self);
    return bool_obj(mp_obj_equal(g->armed, cid)
                    && (mp_uint_t)(mp_hal_ticks_ms() - g->since) >= GUARD_HEAL_MS);
}
static MP_DEFINE_CONST_FUN_OBJ_2(guard_due_obj, guard_due);

static mp_obj_t guard_forgive(mp_obj_t self, mp_obj_t cid_in) {
    guard_obj_t *g = guard_of(self);
    mp_obj_t cid = as_str(cid_in);
    if (mp_obj_equal(g->armed, cid)) {
        guard_release(self);
    }
    return bool_obj(guard_edit(g, MOY_LEDGER_FORGIVE, cid, mp_const_none));
}
static MP_DEFINE_CONST_FUN_OBJ_2(guard_forgive_obj, guard_forgive);

static mp_obj_t guard_broken_ids(mp_obj_t self) {
    guard_obj_t *g = guard_of(self);
    size_t n, sn;
    const char *s;
    const char *slot = guard_slot(g, &n);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    if (slot != NULL && moy_ledger_section(slot, n, "strikes", &s, &sn)) {
        int c = moy_jobj_members(s, sn, NULL, 0);
        for (int i = 0; i < c; i++) {
            moy_jmem_t m;
            if (moy_jobj_at(s, sn, i, &m) && moy_ledger_strikes(slot, n, m.k, m.kn) >= GUARD_STRIKES) {
                mp_obj_t key = mp_obj_new_str_copy(&mp_type_str, (const byte *)m.k, m.kn);
                mp_obj_list_append(out, json_call(MP_QSTR_loads, key));
            }
        }
    }
    return mp_call_function_1(mp_load_global(MP_QSTR_sorted), out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(guard_broken_ids_obj, guard_broken_ids);

static const mp_rom_map_elem_t guard_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_STRIKES), MP_ROM_INT(GUARD_STRIKES) },
    { MP_ROM_QSTR(MP_QSTR_HEAL_FRAMES), MP_ROM_INT(GUARD_HEAL_FRAMES) },
    { MP_ROM_QSTR(MP_QSTR_HEAL_MS), MP_ROM_INT(GUARD_HEAL_MS) },
    { MP_ROM_QSTR(MP_QSTR_strikes), MP_ROM_PTR(&guard_strikes_obj) },
    { MP_ROM_QSTR(MP_QSTR_disabled), MP_ROM_PTR(&guard_disabled_obj) },
    { MP_ROM_QSTR(MP_QSTR_last_open), MP_ROM_PTR(&guard_last_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_arm), MP_ROM_PTR(&guard_arm_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&guard_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_due), MP_ROM_PTR(&guard_due_obj) },
    { MP_ROM_QSTR(MP_QSTR_heal), MP_ROM_PTR(&guard_heal_obj) },
    { MP_ROM_QSTR(MP_QSTR_release), MP_ROM_PTR(&guard_release_obj) },
    { MP_ROM_QSTR(MP_QSTR_forgive), MP_ROM_PTR(&guard_forgive_obj) },
    { MP_ROM_QSTR(MP_QSTR_broken_ids), MP_ROM_PTR(&guard_broken_ids_obj) },
};
static MP_DEFINE_CONST_DICT(guard_locals, guard_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    guard_type, MP_QSTR_CrashGuard, MP_TYPE_FLAG_NONE,
    make_new, guard_make_new,
    locals_dict, &guard_locals
    );

static mp_obj_t mod_set_mirror(mp_obj_t hook) {
    MP_STATE_VM(moy_spine_mirror) = hook;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_set_mirror_obj, mod_set_mirror);

// kernel(fresh) -> (apps, back, returns): views of the kernel's own
// tables (moy_route.h's moy_spine_kernel), made at the first call and never
// freed, so a VM stop leaves them for the next VM. The views own nothing: their
// finalisers free no table. The registry is cleared at every call (the console
// registers its apps at each start); `fresh` also puts the back-stack and the
// return records back as they are made, which every start but a return start
// asks for.
static mp_obj_t mod_kernel(mp_obj_t fresh) {
    const moy_spine_kernel_t *k = moy_spine_kernel(&spine_mem);
    if (k == NULL) {
        no_memory();
    }
    moy_apps_clear(k->apps);
    if (mp_obj_is_true(fresh)) {
        moy_back_reset(k->back);
        moy_returns_reset(k->returns);
    }
    apps_obj_t *a = mp_obj_malloc_with_finaliser(apps_obj_t, &apps_type);
    a->a = k->apps;
    a->own = false;
    back_obj_t *b = mp_obj_malloc_with_finaliser(back_obj_t, &back_type);
    b->b = k->back;
    b->own = false;
    b->top_q = MP_QSTRnull;
    returns_obj_t *r = mp_obj_malloc_with_finaliser(returns_obj_t, &returns_type);
    r->r = k->returns;
    r->apps = MP_OBJ_FROM_PTR(a);
    r->own = false;
    mp_obj_t t[3] = { MP_OBJ_FROM_PTR(a), MP_OBJ_FROM_PTR(b), MP_OBJ_FROM_PTR(r) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_kernel_obj, mod_kernel);
#endif

// kernel_settings(save, fresh) -> Settings: a view of the kernel's settings
// rows (moy_spine_kernel's), which outlive the VM, writing through `save`. Its
// finaliser frees no row and takes its saver away, so with no VM a dirty row
// waits for the next start's view. `fresh` empties the rows, as every start but
// a return start asks (the console loads system/settings into them next).
static mp_obj_t mod_kernel_settings(mp_obj_t save, mp_obj_t fresh) {
    const moy_spine_kernel_t *k = moy_spine_kernel(&spine_mem);
    if (k == NULL) {
        no_memory();
    }
    if (mp_obj_is_true(fresh)) {
        uint32_t rows;
        moy_settings_load(k->settings, "{}", 2, &rows);
    }
    settings_obj_t *o = mp_obj_malloc_with_finaliser(settings_obj_t, &settings_type);
    o->s = k->settings;
    o->save = save;
    o->own = false;
    #if defined(MOY_ON_BOARD) && !defined(MOY_HAS_PSRAM)
    o->keeps = false;
    #else
    o->keeps = true;
    #endif
    o->file_cap = 0;
    o->file = NULL;
    o->file_view = MP_OBJ_NULL;
    moy_settings_saver(o->s, settings_saver, o);
    return MP_OBJ_FROM_PTR(o);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_kernel_settings_obj, mod_kernel_settings);

// kernel_prefs(save, fresh) -> Prefs: a view of the kernel's apps' prefs
// (moy_spine_kernel's), which outlive the VM, writing through `save`, as
// kernel_settings is of its settings rows. `fresh` empties every store, as
// every start but a return start asks (the console loads the files next).
static mp_obj_t mod_kernel_prefs(mp_obj_t save, mp_obj_t fresh) {
    const moy_spine_kernel_t *k = moy_spine_kernel(&spine_mem);
    if (k == NULL) {
        no_memory();
    }
    if (mp_obj_is_true(fresh)) {
        moy_prefs_clear(k->prefs);
    }
    return MP_OBJ_FROM_PTR(prefs_view(k->prefs, save, false));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_kernel_prefs_obj, mod_kernel_prefs);

// -- the module --------------------------------------------------------------------

static const mp_rom_map_elem_t moy_spine_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_spine) },
    #ifdef MOY_CONSOLE
    { MP_ROM_QSTR(MP_QSTR_Table), MP_ROM_PTR(&table_type) },
    { MP_ROM_QSTR(MP_QSTR_AppRegistry), MP_ROM_PTR(&apps_type) },
    { MP_ROM_QSTR(MP_QSTR_BackStack), MP_ROM_PTR(&back_type) },
    { MP_ROM_QSTR(MP_QSTR_Returns), MP_ROM_PTR(&returns_type) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_Settings), MP_ROM_PTR(&settings_type) },
    { MP_ROM_QSTR(MP_QSTR_Prefs), MP_ROM_PTR(&prefs_type) },
    #ifdef MOY_CONSOLE
    { MP_ROM_QSTR(MP_QSTR_StaleHandle), MP_ROM_PTR(&stale_type) },
    { MP_ROM_QSTR(MP_QSTR_CrashGuard), MP_ROM_PTR(&guard_type) },
    { MP_ROM_QSTR(MP_QSTR_set_mirror), MP_ROM_PTR(&mod_set_mirror_obj) },
    { MP_ROM_QSTR(MP_QSTR_kernel), MP_ROM_PTR(&mod_kernel_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR_kernel_settings), MP_ROM_PTR(&mod_kernel_settings_obj) },
    { MP_ROM_QSTR(MP_QSTR_kernel_prefs), MP_ROM_PTR(&mod_kernel_prefs_obj) },
    { MP_ROM_QSTR(MP_QSTR_SLOT_BITS), MP_ROM_INT(8) },
    { MP_ROM_QSTR(MP_QSTR_KIND_SHIFT), MP_ROM_INT(MOY_HTAB_KIND_SHIFT) },
    { MP_ROM_QSTR(MP_QSTR_GEN_SHIFT), MP_ROM_INT(MOY_HTAB_GEN_SHIFT) },
    { MP_ROM_QSTR(MP_QSTR_GEN_MAX), MP_ROM_INT(MOY_HTAB_GEN_MAX) },
    { MP_ROM_QSTR(MP_QSTR_SLOTS), MP_ROM_INT(MOY_HTAB_SLOTS) },
    { MP_ROM_QSTR(MP_QSTR_ID_MAX), MP_ROM_INT(MOY_ID_MAX) },
    { MP_ROM_QSTR(MP_QSTR_KIND_APP), MP_ROM_INT(MOY_KIND_APP) },
    { MP_ROM_QSTR(MP_QSTR_KIND_BUF), MP_ROM_INT(MOY_KIND_BUF) },
    { MP_ROM_QSTR(MP_QSTR_KIND_CANVAS), MP_ROM_INT(MOY_KIND_CANVAS) },
    { MP_ROM_QSTR(MP_QSTR_KIND_SURF), MP_ROM_INT(MOY_KIND_SURF) },
    { MP_ROM_QSTR(MP_QSTR_KIND_OWNER), MP_ROM_INT(MOY_KIND_OWNER) },
    { MP_ROM_QSTR(MP_QSTR_KIND_SRC), MP_ROM_INT(MOY_KIND_SRC) },
    { MP_ROM_QSTR(MP_QSTR_KIND_PEER), MP_ROM_INT(MOY_KIND_PEER) },
    { MP_ROM_QSTR(MP_QSTR_KIND_AUDIO), MP_ROM_INT(MOY_KIND_AUDIO) },
    { MP_ROM_QSTR(MP_QSTR_KIND_CLIP), MP_ROM_INT(MOY_KIND_CLIP) },
    { MP_ROM_QSTR(MP_QSTR_KIND_IMAGE), MP_ROM_INT(MOY_KIND_IMAGE) },
    { MP_ROM_QSTR(MP_QSTR_KIND_ACTOR), MP_ROM_INT(MOY_KIND_ACTOR) },
    { MP_ROM_QSTR(MP_QSTR_KIND_GRANT), MP_ROM_INT(MOY_KIND_GRANT) },
    { MP_ROM_QSTR(MP_QSTR_KIND_LEASE), MP_ROM_INT(MOY_KIND_LEASE) },
    { MP_ROM_QSTR(MP_QSTR_STAYED), MP_ROM_INT(MOY_GOTO_STAYED) },
    { MP_ROM_QSTR(MP_QSTR_PUSHED), MP_ROM_INT(MOY_GOTO_PUSHED) },
    { MP_ROM_QSTR(MP_QSTR_RETURNED), MP_ROM_INT(MOY_GOTO_RETURNED) },
    { MP_ROM_QSTR(MP_QSTR_ROOT), MP_ROM_QSTR(MP_QSTR_launcher) },
    { MP_ROM_QSTR(MP_QSTR_EDITOR), MP_ROM_QSTR(MP_QSTR_menu) },
    { MP_ROM_QSTR(MP_QSTR_ROUTE_HOME), MP_ROM_INT(MOY_ROUTE_HOME) },
    { MP_ROM_QSTR(MP_QSTR_ROUTE_EDITOR), MP_ROM_INT(MOY_ROUTE_EDITOR) },
    { MP_ROM_QSTR(MP_QSTR_ROUTE_APP), MP_ROM_INT(MOY_ROUTE_APP) },
    { MP_ROM_QSTR(MP_QSTR_ROUTE_WINDOW), MP_ROM_INT(MOY_ROUTE_WINDOW) },
};
static MP_DEFINE_CONST_DICT(moy_spine_globals, moy_spine_globals_table);

const mp_obj_module_t moy_spine_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_spine_globals,
};

MP_REGISTER_EXTENSIBLE_MODULE(MP_QSTR_moy_spine, moy_spine_module);
